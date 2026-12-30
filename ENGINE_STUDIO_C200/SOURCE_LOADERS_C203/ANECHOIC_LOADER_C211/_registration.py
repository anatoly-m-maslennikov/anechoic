"""C211's owner-local registration and staging lifecycle, not an IPC contract."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import field
from threading import RLock
from uuid import uuid4

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
    DatabaseCallError,
    DatabaseNotDispatched,
    DatabaseUnavailable,
)

from ._atomic_launch import AtomicProjectionGrant
from ._diagnostics import batch_event, emit, issue_code
from ._file_capture import FileCapture
from ._resident_checkpoint import CheckpointReader
from ._types import (
    AtomicLoadReceipt,
    Change,
    LoadError,
    LoadRequest,
    PipelineReply,
    ProjectBinding,
    Scope,
    WatcherAdmission,
)
from ._watcher import ProjectWatcher, Registration, _absolute
from .load_anechoic__shared import (
    _AtomicStageNotDispatched,
    _load_anechoic_atomic,
    _writer_admitted,
    load_anechoic,
)

_RECORD_CONFIG = ConfigDict(strict=True, extra="forbid")


def _identifier(value: str) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and value == value.strip()
        and not any(c in value for c in "/\\\0")
    )


@dataclass(frozen=True, slots=True, eq=False, config=_RECORD_CONFIG)
class AdmittedProject:
    """Supplied by admission; the folder and Manifest do not confer coverage."""

    folder: str
    manifest: str
    admission: WatcherAdmission
    server_instance: str
    adapter: InstanceOf[C209Adapter] = field(repr=False)
    writer: Connection = field(repr=False)
    statement_grant: AdmissionContext = field(repr=False)
    batch_grant: BatchAdmissionContext = field(repr=False)
    projection: AtomicProjectionGrant | None = field(default=None, repr=False)
    startup_id: str | None = None
    checkpoint_reader: InstanceOf[CheckpointReader] | None = field(
        default=None, repr=False
    )

    def verify(self) -> None:
        """Verify the writer and grants against the issuing adapter.

        C202 accepts a handle UUID only on the issuing server. EP23 receipts
        identify that handle without asserting a separate server identity.
        """
        if (
            not _absolute(os.fsencode(self.folder))
            or not self.manifest.strip()
            or not self.server_instance.strip()
            or (
                self.projection is not None
                and not self.admission.project_declaration
            )
            or not isinstance(self.adapter, C209Adapter)
            or self.adapter._server_instance != self.server_instance
            or not _writer_admitted(
                self.writer,
                self.statement_grant,
                self.batch_grant,
                self.admission.scope,
            )
        ):
            raise ValueError(
                "Project selection or issued C211 writer does not match"
            )
        self.adapter._check_handle(self.writer, "RW")
        self.adapter._execute_context(self.statement_grant)
        self.adapter._execute_batch_context(self.batch_grant)
        if self.checkpoint_reader is not None:
            self.checkpoint_reader.verify(self)


def project_binding(project: AdmittedProject) -> ProjectBinding:
    """Use only the admitted identities, without issuing access."""
    watch = project.admission
    return ProjectBinding(
        watch.scope,
        project.folder,
        project.manifest,
        project.writer.database,
        project.writer.storage_id,
        project.server_instance,
        watch.watcher_id,
        watch.roots,
        watch.project_declaration,
    )


@dataclass(frozen=True, slots=True, eq=False, config=_RECORD_CONFIG)
class RegisteredProject:
    project: AdmittedProject
    attempt_id: str
    watch: Registration


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class ForegroundStart:
    registration: RegisteredProject
    staging: PipelineReply


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class ContinuousStage:
    registration: RegisteredProject
    outcome: PipelineReply | InstanceOf[Exception]


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class Removal:
    registration: RegisteredProject
    invocation_id: str


class StagingUncertain(RuntimeError):
    """The local registration survives, but the EP23 result cannot settle it.

    Any observed reply is uncorrelated evidence, not a settlement receipt.
    """

    def __init__(self, message: str, observed: PipelineReply | None) -> None:
        super().__init__(message)
        self.observed = observed


@dataclass(slots=True, config=_RECORD_CONFIG)
class _Work:
    registration: RegisteredProject
    generation: str | None = None
    settled: bool = False
    frozen: bool = False
    reconcile_pending: bool = False
    removal_started: bool = False


def _correlates_error(
    error: LoadError,
    transactions: tuple[str, ...],
    attempt_id: str,
    *,
    atomic: bool,
) -> bool:
    """Match EP23 failure evidence to the confirmed transaction sequence.

    An empty sequence has no confirmed attempt start. An atomic stage that
    was not dispatched is terminal with only its start receipt and no marker.
    An unknown stage commit likewise skips the marker but remains unresolved.
    """
    additional = error.additional_errors
    start = attempt_id + "/start"
    if isinstance(error, _AtomicStageNotDispatched):
        return atomic and transactions == (start,) and not additional
    if not transactions:
        return not additional
    if atomic and error.code == "projection_failed":
        return (
            transactions == (start, attempt_id + "/stage") and not additional
        )
    if transactions == (start, attempt_id + "/failed"):
        return not additional and not error.is_unknown
    if transactions != (start,):
        return False
    if error.code == "commit_outcome_unknown":
        return not additional
    return (
        len(additional) == 1
        and not additional[0].confirmed_effects
        and not additional[0].additional_errors
    )


def _correlates(
    reply: PipelineReply, request: LoadRequest, writer: Connection, basis=None
) -> bool:
    effects = reply.confirmed_effects
    if any(
        effect.connection_id != writer.connection_id or not effect.commit_id
        for effect in effects
    ):
        return False
    transactions = tuple(effect.transaction_id for effect in effects)
    start = request.attempt_id + "/start"
    if (error := reply.error) is not None:
        return effects == error.confirmed_effects and _correlates_error(
            error,
            transactions,
            request.attempt_id,
            atomic=basis is not None,
        )
    commit = reply.result
    return (
        commit is not None
        and (
            (isinstance(commit, AtomicLoadReceipt) and commit.basis == basis)
            if basis is not None
            else not isinstance(commit, AtomicLoadReceipt)
        )
        and commit.request == request
        and transactions == (start, request.attempt_id + "/stage")
        and commit.confirmed_effects == effects
        and commit.database_commit == effects[-1]
    )


def _recoverable_abort(reply: PipelineReply, request: LoadRequest) -> bool:
    return (
        request.phase == "continuous"
        and not request.reconcile
        and reply.error is not None
        and reply.error.code == "transaction_aborted"
        and not reply.is_unknown
        and tuple(item.transaction_id for item in reply.confirmed_effects)
        == (request.attempt_id + "/start", request.attempt_id + "/failed")
    )


class ProjectRegistrations:
    """Serialize lifecycle calls across peers of one resident ProjectWatcher.

    Start is single-use per admitted scope. A confirmed continuous abort may
    schedule one fresh inventory; no failure causes replay, rollback, or Ready.
    """

    def __init__(
        self,
        watcher: ProjectWatcher,
        *,
        stopping: Callable[[], bool] = lambda: False,
        _new_id: Callable[[], str] | None = None,
    ) -> None:
        self._watcher = watcher
        self._stopping = stopping
        self._new_id = _new_id if _new_id is not None else lambda: uuid4().hex
        self._lock = RLock()
        self._staging = False
        self._started: set[Scope] = set()
        self._work: dict[Scope, _Work] = {}
        self._attempts: set[str] = set()
        self._generations: set[str] = set()

    @contextmanager
    def _serial_staging(self) -> Iterator[None]:
        with self._lock:
            if self._staging:
                raise RuntimeError("Project staging is already running")
            self._staging = True
            try:
                yield
            finally:
                self._staging = False

    def registered(self, scope: Scope) -> RegisteredProject | None:
        """Retained registration evidence, not a current observation or Ready verdict."""
        with self._lock:
            work = self._work.get(scope)
            return None if work is None else work.registration

    def start(
        self,
        project: AdmittedProject,
        attempt_id: str,
        generation: str,
        *,
        pin_predecessor: bool = False,
        expected_previous: str | None = None,
    ) -> ForegroundStart:
        """Register the watch before proposing the initial batch.

        EP23 independently inventories the same admitted roots during capture.
        If the proposal's inventory fails, no database call has been dispatched
        and the local work is settled.
        """
        with self._serial_staging():
            if not _identifier(attempt_id) or not _identifier(generation):
                raise ValueError(
                    "Expected a foreground attempt and generation"
                )
            admission = project.admission
            scope = admission.scope
            if scope in self._started:
                raise ValueError(
                    "This admitted Project already attempted registration"
                )
            project.verify()
            self._attempts.add(attempt_id)
            self._generations.add(generation)
            self._started.add(scope)
            reader = project.checkpoint_reader
            watch = (
                self._watcher.register(admission, checkpointed=True)
                if reader is not None
                else self._watcher.register(admission)
            )
            registration = RegisteredProject(project, attempt_id, watch)
            work = self._work[scope] = _Work(registration)

            try:
                if reader is not None:
                    emit(
                        "watcher_registered",
                        project=scope.project,
                        registration=attempt_id,
                        attempt=attempt_id,
                        phase="foreground",
                        path=project.folder,
                    )
                fence = (
                    self._watcher.fence(watch) if reader is not None else None
                )
                previous, capture = (
                    (None, FileCapture(watch.admission))
                    if reader is None
                    else reader.read(project, attempt_id)
                )
                if fence is not None:
                    capture.is_current = lambda: (
                        self._watcher.fence(watch) == fence
                    )
                if pin_predecessor and previous != expected_previous:
                    work.settled = True
                    return ForegroundStart(
                        registration,
                        PipelineReply(
                            error=LoadError("stale_checkpoint_predecessor")
                        ),
                    )
                paths = capture.initial_paths()
            except (
                OSError,
                DatabaseCallError,
                DatabaseNotDispatched,
                DatabaseUnavailable,
            ) as error:
                work.settled = True
                return ForegroundStart(
                    registration,
                    PipelineReply(error=LoadError("read_source", cause=error)),
                )
            request = LoadRequest(
                attempt_id,
                scope,
                admission.watcher_id,
                generation,
                previous,
                "foreground",
                admission.coverage,
                tuple(Change("created", path) for path in paths),
                registration=attempt_id,
            )
            return ForegroundStart(
                registration,
                self._dispatch(
                    work, request, capture if reader is not None else None
                ),
            )

    def _dispatch(
        self, work: _Work, request: LoadRequest, capture=None
    ) -> PipelineReply:
        registration = work.registration
        project = registration.project
        work.settled = False
        work.frozen = True
        batch_event(
            request,
            "batch_begin",
            registration=registration.attempt_id,
            change_count=len(request.changes),
            reconcile=request.reconcile,
        )
        basis = None
        program = project.projection
        if program is None:
            reply = load_anechoic(
                project.adapter,
                project.writer,
                registration.watch.admission,
                request,
                statement_grant=project.statement_grant,
                batch_grant=project.batch_grant,
                **({"capture": capture} if capture is not None else {}),
            )
        else:
            basis, statements = program.bind(project, request)
            try:
                receipt = _load_anechoic_atomic(
                    project.adapter,
                    project.writer,
                    registration.watch.admission,
                    request,
                    statement_grant=project.statement_grant,
                    batch_grant=project.batch_grant,
                    server_instance=project.server_instance,
                    projection_basis=basis,
                    checked_projection=statements,
                    startup_id=(
                        project.startup_id
                        if request.phase == "foreground"
                        else None
                    ),
                )
            except LoadError as error:
                reply = PipelineReply(
                    error=error, confirmed_effects=error.confirmed_effects
                )
            else:
                reply = PipelineReply(
                    result=receipt, confirmed_effects=receipt.confirmed_effects
                )
        if not isinstance(reply, PipelineReply) or not _correlates(
            reply, request, project.writer, basis
        ):
            batch_event(
                request,
                "batch_failed",
                error=True,
                registration=registration.attempt_id,
                code="uncorrelated_reply",
                disposition="unknown",
            )
            raise StagingUncertain(
                "Uncorrelated staging reply",
                reply if isinstance(reply, PipelineReply) else None,
            )
        work.settled = not reply.is_unknown
        if reply.result is not None:
            work.generation = request.generation
            work.frozen = False
            capture_counts = (
                {}
                if capture is None
                else {
                    "body_reads": capture.body_reads,
                    "reused_bodies": capture.reused_bodies,
                }
            )
            batch_event(
                request,
                "batch_committed",
                registration=registration.attempt_id,
                generation=request.generation,
                commit=reply.result.database_commit.commit_id,
                issue_count=len(reply.result.format_issues),
                reconcile=request.reconcile,
                **capture_counts,
            )
        elif reply.error is not None:
            work.reconcile_pending = _recoverable_abort(reply, request) or (
                request.phase == "continuous"
                and not request.reconcile
                and not reply.is_unknown
                and reply.error.code == "capture_superseded"
            )
            batch_event(
                request,
                "batch_failed",
                error=True,
                registration=registration.attempt_id,
                code=issue_code(reply.error.code),
                disposition="unknown" if reply.is_unknown else "refused",
                reconcile_pending=work.reconcile_pending,
            )
        return reply

    @staticmethod
    def _can_stage(work: _Work) -> bool:
        return (
            work.generation is not None
            and work.settled
            and not work.frozen
            and not work.removal_started
        )

    def drain(self) -> tuple[ContinuousStage, ...]:
        """Process changes, then reconcile previously confirmed aborts once."""
        with self._serial_staging():
            outcomes: list[ContinuousStage] = []
            pending = {
                work.registration.watch: work
                for work in self._work.values()
                if work.reconcile_pending
            }
            for batch in self._watcher.drain():
                if self._stopping():
                    break
                work = self._work.get(batch.registration.admission.scope)
                if (
                    work is None
                    or batch.registration is not work.registration.watch
                ):
                    continue
                if batch.loss is not None and (
                    self._can_stage(work) or batch.registration in pending
                ):
                    pending.pop(batch.registration, None)
                    emit(
                        "watcher_event_loss",
                        error=True,
                        project=batch.registration.admission.scope.project,
                        registration=work.registration.attempt_id,
                        attempt=work.registration.attempt_id,
                        phase="continuous",
                        path=work.registration.project.folder,
                        reason=batch.loss,
                    )
                    outcome = self._reconcile(
                        work, fence=batch.fence, rearm=True
                    )
                elif self._can_stage(work):
                    outcome = self._continuous(
                        work, batch.changes, fence=batch.fence
                    )
                else:
                    continue
                outcomes.append(ContinuousStage(work.registration, outcome))
            for work in pending.values():
                if self._stopping():
                    break
                outcome = self._reconcile(work)
                outcomes.append(ContinuousStage(work.registration, outcome))
            return tuple(outcomes)

    def _reconcile(
        self, work: _Work, *, fence=None, rearm=False
    ) -> PipelineReply | Exception:
        work.reconcile_pending = False
        registration = work.registration
        if registration.project.checkpoint_reader is not None:
            scope = registration.project.admission.scope
            emit(
                "reconcile_started",
                project=scope.project,
                registration=registration.attempt_id,
                phase="continuous",
                path=registration.project.folder,
            )
            outcome = self._continuous(
                work, (), reconcile=True, fence=fence, rearm=rearm
            )
            committed = (
                isinstance(outcome, PipelineReply)
                and outcome.result is not None
            )
            emit(
                "reconcile_finished",
                error=not committed,
                project=scope.project,
                registration=registration.attempt_id,
                phase="continuous",
                path=registration.project.folder,
                disposition="draining" if committed else "paused",
            )
            return outcome
        try:
            paths = FileCapture(registration.watch.admission).initial_paths()
        except OSError as error:
            emit(
                "reconcile_failed",
                error=True,
                project=registration.project.admission.scope.project,
                registration=registration.attempt_id,
                code="read_source",
                disposition="not_dispatched",
            )
            return PipelineReply(error=LoadError("read_source", cause=error))
        return self._continuous(
            work,
            tuple(Change("changed", path) for path in paths),
            reconcile=True,
        )

    def _continuous(
        self,
        work: _Work,
        changes: tuple[Change, ...],
        *,
        reconcile: bool = False,
        fence: int | None = None,
        rearm: bool = False,
    ) -> PipelineReply | Exception:
        work.frozen = True
        work.settled = False
        dispatching = False
        try:
            admission = work.registration.watch.admission
            token = self._new_id()
            if not _identifier(token):
                raise ValueError("Invalid continuous staging identity")
            attempt = f"c211-attempt-{token}"
            project = work.registration.project
            capture = None
            if project.checkpoint_reader is not None:
                watch = work.registration.watch
                if rearm:
                    self._watcher.rearm(watch)
                epoch = self._watcher.fence(watch) if fence is None else fence
                latest, capture = project.checkpoint_reader.read(
                    project, attempt
                )
                if latest != work.generation:
                    raise OSError(
                        "C211 staging predecessor differs from committed watcher state"
                    )
                capture.is_current = lambda: (
                    self._watcher.fence(watch) == epoch
                )
                changes = capture.propose(changes)
            request = LoadRequest(
                attempt,
                admission.scope,
                admission.watcher_id,
                f"c211-generation-{token}",
                work.generation,
                "continuous",
                admission.coverage,
                changes,
                reconcile=reconcile,
                checkpoint_inventory=capture is not None,
                registration=work.registration.attempt_id,
            )
            if (
                request.attempt_id in self._attempts
                or request.generation in self._generations
            ):
                raise ValueError("Reused continuous staging identity")
            self._attempts.add(request.attempt_id)
            self._generations.add(request.generation)
            dispatching = True
            return self._dispatch(work, request, capture)
        except Exception as error:  # noqa: BLE001 - expose faults without dropping peers
            if not dispatching:
                work.settled = True
            if not isinstance(error, StagingUncertain):
                emit(
                    "watcher_paused",
                    error=True,
                    project=work.registration.project.admission.scope.project,
                    registration=work.registration.attempt_id,
                    phase="continuous",
                    disposition="unknown" if dispatching else "not_dispatched",
                    code="batch_dispatch_failed",
                )
            return error

    def remove(
        self, registration: RegisteredProject, invocation_id: str
    ) -> Removal:
        with self._lock:
            if (
                not _identifier(invocation_id)
                or invocation_id == registration.attempt_id
            ):
                raise ValueError("Expected a distinct removal invocation")
            scope = registration.project.admission.scope
            work = self._work.get(scope)
            if work is None or work.registration is not registration:
                raise KeyError("Not this Project's confirmed registration")
            if not work.settled or work.removal_started:
                raise RuntimeError("Project work or removal has not settled")
            work.removal_started = True
            self._watcher.remove(registration.watch)
            del self._work[scope]
            return Removal(registration, invocation_id)
