"""C211's owner-local registration and staging lifecycle, not an IPC contract."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import RLock
from uuid import uuid4

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)

from ._watcher import ProjectWatcher, Registration, _absolute
from ._file_capture import FileCapture
from ._types import (
    Change,
    LoadError,
    LoadRequest,
    PipelineReply,
    Scope,
    WatcherAdmission,
)
from .load_anechoic__shared import _writer_admitted, load_anechoic


def _identifier(value: str) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and value == value.strip()
        and not any(c in value for c in "/\\\0")
    )


@dataclass(frozen=True, slots=True, eq=False)
class AdmittedProject:
    """Supplied by admission; the folder and Manifest do not confer coverage."""

    folder: str
    manifest: str
    admission: WatcherAdmission
    server_instance: str
    adapter: C209Adapter = field(repr=False)
    writer: Connection = field(repr=False)
    statement_grant: AdmissionContext = field(repr=False)
    batch_grant: BatchAdmissionContext = field(repr=False)

    def verify(self) -> None:
        if (
            not _absolute(os.fsencode(self.folder))
            or not self.manifest.strip()
            or not self.server_instance.strip()
            or not isinstance(self.adapter, C209Adapter)
            or self.adapter._server_instance != self.server_instance
            or not _writer_admitted(
                self.writer,
                self.statement_grant,
                self.batch_grant,
                self.admission.scope,
            )
        ):
            raise ValueError("Project selection or issued C211 writer does not match")
        # A C209 handle is bound to its issuing adapter; C202 accepts its UUID
        # only on the server that issued it. EP23 receipts carry that handle ID,
        # not a second server field to take on trust from the reply.
        self.adapter._check_handle(self.writer, "RW")
        self.adapter._execute_context(self.statement_grant)
        self.adapter._execute_batch_context(self.batch_grant)


@dataclass(frozen=True, slots=True, eq=False)
class RegisteredProject:
    project: AdmittedProject
    attempt_id: str
    watch: Registration


@dataclass(frozen=True, slots=True)
class ForegroundStart:
    registration: RegisteredProject
    staging: PipelineReply


@dataclass(frozen=True, slots=True)
class ContinuousStage:
    registration: RegisteredProject
    outcome: PipelineReply | Exception


@dataclass(frozen=True, slots=True)
class Removal:
    registration: RegisteredProject
    invocation_id: str


class StagingUncertain(RuntimeError):
    """The local registration survives, but the EP23 result cannot settle it."""

    def __init__(self, message: str, observed: PipelineReply | None) -> None:
        super().__init__(message)
        self.observed = observed  # Uncorrelated evidence, not a settlement receipt.


@dataclass(slots=True)
class _Work:
    registration: RegisteredProject
    generation: str | None = None
    settled: bool = False
    frozen: bool = False
    removal_started: bool = False


def _correlates_error(
    error: LoadError, transactions: tuple[str, ...], attempt_id: str
) -> bool:
    additional = error.additional_errors
    if not transactions:  # No confirmed attempt/start.
        return not additional
    start = attempt_id + "/start"
    if transactions == (start, attempt_id + "/failed"):
        return not additional and not error.is_unknown
    if transactions != (start,):
        return False
    # EP23 skips /failed after an unknown stage commit. Otherwise a
    # missing marker receipt must have a corresponding marker error.
    if error.code == "commit_outcome_unknown":
        return not additional
    return (
        len(additional) == 1
        and not additional[0].confirmed_effects
        and not additional[0].additional_errors
    )


def _correlates(reply: PipelineReply, request: LoadRequest, writer: Connection) -> bool:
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
            error, transactions, request.attempt_id
        )
    commit = reply.result
    return (
        commit is not None
        and commit.request == request
        and transactions == (start, request.attempt_id + "/stage")
        and commit.confirmed_effects == effects
        and commit.database_commit == effects[-1]
    )


class ProjectRegistrations:
    """Serialize lifecycle calls across peers of one resident ProjectWatcher.

    Start is single-use per admitted scope. Only a confirmed stage commit
    enables another batch. No failure causes replay, rollback, or sets Ready.
    """

    def __init__(
        self, watcher: ProjectWatcher, *, _new_id: Callable[[], str] | None = None
    ) -> None:
        self._watcher = watcher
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
        self, project: AdmittedProject, attempt_id: str, generation: str
    ) -> ForegroundStart:
        with self._serial_staging():
            if not _identifier(attempt_id) or not _identifier(generation):
                raise ValueError("Expected a foreground attempt and generation")
            admission = project.admission
            scope = admission.scope
            if scope in self._started:
                raise ValueError("This admitted Project already attempted registration")
            project.verify()
            self._attempts.add(attempt_id)
            self._generations.add(generation)
            self._started.add(scope)
            watch = self._watcher.register(admission)
            registration = RegisteredProject(project, attempt_id, watch)
            work = self._work[scope] = _Work(registration)

            # Propose the batch only after registering. EP23 independently
            # inventories the same admitted roots again during actual capture.
            try:
                paths = FileCapture(watch.admission).initial_paths()
            except OSError as error:
                work.settled = True  # No database call was dispatched.
                return ForegroundStart(
                    registration,
                    PipelineReply(error=LoadError("read_source", cause=error)),
                )
            request = LoadRequest(
                attempt_id,
                scope,
                admission.watcher_id,
                generation,
                None,
                "foreground",
                admission.coverage,
                tuple(Change("created", path) for path in paths),
            )
            return ForegroundStart(registration, self._dispatch(work, request))

    def _dispatch(self, work: _Work, request: LoadRequest) -> PipelineReply:
        registration = work.registration
        project = registration.project
        work.settled = False
        work.frozen = True
        reply = load_anechoic(
            project.adapter,
            project.writer,
            registration.watch.admission,
            request,
            statement_grant=project.statement_grant,
            batch_grant=project.batch_grant,
        )
        if not isinstance(reply, PipelineReply) or not _correlates(
            reply, request, project.writer
        ):
            raise StagingUncertain(
                "Uncorrelated staging reply",
                reply if isinstance(reply, PipelineReply) else None,
            )
        work.settled = not reply.is_unknown
        if reply.result is not None:
            work.generation = request.generation
            work.frozen = False
        return reply

    def drain(self) -> tuple[ContinuousStage, ...]:
        """Dispatch each eligible observed batch at most once.

        Expose faults separately from EP23 replies so a Project cannot hide or
        prevent settlement for peers in the same drain. Never dispatch queued
        changes for a terminal Project, even if its registration still exists.
        """
        with self._serial_staging():
            outcomes: list[ContinuousStage] = []
            for batch in self._watcher.drain():
                admission = batch.registration.admission
                work = self._work.get(admission.scope)
                if (
                    work is None
                    or batch.registration is not work.registration.watch
                    or not batch.changes
                    or work.generation is None
                    or not work.settled
                    or work.frozen
                    or work.removal_started
                ):
                    continue
                outcome = self._continuous(work, batch.changes)
                outcomes.append(ContinuousStage(work.registration, outcome))
            return tuple(outcomes)

    def _continuous(
        self, work: _Work, changes: tuple[Change, ...]
    ) -> PipelineReply | Exception:
        work.frozen = True
        work.settled = False
        dispatching = False
        try:
            admission = work.registration.watch.admission
            token = self._new_id()
            if not _identifier(token):
                raise ValueError("Invalid continuous staging identity")
            request = LoadRequest(
                f"c211-attempt-{token}",
                admission.scope,
                admission.watcher_id,
                f"c211-generation-{token}",
                work.generation,
                "continuous",
                admission.coverage,
                changes,
            )
            if (
                request.attempt_id in self._attempts
                or request.generation in self._generations
            ):
                raise ValueError("Reused continuous staging identity")
            self._attempts.add(request.attempt_id)
            self._generations.add(request.generation)
            dispatching = True
            return self._dispatch(work, request)
        except Exception as error:  # noqa: BLE001 - expose faults without dropping peers
            if not dispatching:
                work.settled = True
            return error

    def remove(self, registration: RegisteredProject, invocation_id: str) -> Removal:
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
