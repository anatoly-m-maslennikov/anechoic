"""C201's single-dispatch atomic foreground startup observer."""

from contextlib import ExitStack, contextmanager
from threading import Event, RLock
from time import monotonic
from uuid import uuid4

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from . import _loader_replies
from ._c202_process import ServerUnavailable
from ._loader_launch import launch_loader
from ._resident_staging import ResidentStaging, _binding
from ._startup_marker import (
    ForegroundSelection,
    ObservedForeground,
    ProjectReadBinding,
    read_foreground,
)
from ._startup_outcomes import (
    StartupOutcomeObservation,
    StartupReadPins,
    read_startup_outcomes,
)
from .formal_work import ProjectFormalTrigger, read_pending_formal_work

_STARTUP_TICK_SECONDS = 0.1


class ForegroundStartupError(RuntimeError):
    """A terminal startup signal, with any independently confirmed effects."""

    def __init__(self, error, *, confirmed_effects=(), foreground=None):
        self.error = error
        self.code = error["code"]
        self.confirmed_effects = confirmed_effects
        self.foreground = foreground
        super().__init__(f"Foreground startup ended: {self.code}")


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class AtomicStageCommit:
    connection_id: str
    transaction_id: str
    commit_id: str


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class AtomicStageSelection:
    attempt_id: str
    generation: str


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class AtomicPublication:
    selection: AtomicStageSelection
    model_basis: str
    artifact: str
    database_commit: AtomicStageCommit


class AtomicResidentProject:
    """Observe foreground; only the final persisted owner chain can publish Ready."""

    def __init__(
        self,
        owner,
        staging,
        projection,
        *,
        startup_id,
        startup_reader,
        shutdown=None,
    ):
        self._owner = owner
        self.staging = staging
        self._projection = projection.copy()
        self._startup_id = startup_id
        self._startup_reader = startup_reader
        self._shutdown = Event() if shutdown is None else shutdown
        self._lifecycle = RLock()
        self._foreground: ForegroundSelection | None = None
        self._observed: ObservedForeground | None = None
        self._exchange: _loader_replies.LoaderStartObservation | None = None
        self._failure: ForegroundStartupError | None = None
        self._stop_error: RuntimeError | None = None
        self._publication: AtomicPublication | None = None
        self._tools = None
        self._stopped = False
        self.uncertain = False

    @property
    def admission(self):
        return self._owner.admission

    @property
    def readiness(self):
        with self._lifecycle:
            if self._stopped or self._publication is None:
                return None
            try:
                self.check_startup()
            except ForegroundStartupError:
                return None
            return self._publication

    @property
    def committed_model_image(self):
        with self._lifecycle:
            if self.readiness is None:
                raise ValueError("Project has no Ready Model package")
            return self._owner._projection.image

    def _halt(self, error, reply=None):
        if reply is not None:
            self.uncertain |= (
                reply.outcome_unknown
                or reply.registration_settlement == "unknown"
            )
        self._failure = ForegroundStartupError(
            error,
            confirmed_effects=() if reply is None else reply.confirmed_effects,
            foreground=self._observed,
        )
        return self._failure

    def check_startup(self) -> None:
        """Check the same EP38 for a late terminal signal before advancing."""
        with self._lifecycle:
            if self._failure is not None:
                raise self._failure
            reply = None if self._exchange is None else self._exchange.reply
            if reply is not None and reply.error is not None:
                raise self._halt(reply.error, reply)
            if self._stopped or self._shutdown.is_set():
                raise self._halt({"code": "startup_stopped"}, reply)
            try:
                self._owner._alive()
                self.staging.require_alive()
            except ServerUnavailable as error:
                self.uncertain |= self._exchange is not None
                raise self._halt(
                    {"code": "startup_service_unavailable"}, reply
                ) from error

    def start(self) -> ObservedForeground:
        """Issue EP38 once and advance only on the exact C209 marker."""
        with self._lifecycle:
            if self._foreground is not None:
                raise RuntimeError("Project foreground startup is single-use")
            self.check_startup()
            scope = self.admission.scope
            instance = scope.instance_id
            _, _, read = self._startup_reader
            self._foreground = ForegroundSelection(
                project=scope.project,
                runtime=scope.runtime,
                instance_id=instance,
                database=read.database,
                storage_id=read.storage_id,
                server_instance=self.admission.server_instance,
                startup_id=self._startup_id,
                attempt_id=f"start-{instance}",
                generation=f"generation-{instance}",
                model_sha256=self._projection["model"],
                artifact_sha256=self._projection["artifact"],
            )
            exchange = self._exchange = _loader_replies.LoaderStartObservation(
                self.staging.child.address,
                self.staging.binding,
                self._foreground.attempt_id,
                self._foreground.generation,
                self.staging.writer_id,
                self._projection,
            )
        return self._observe_foreground(exchange, self._foreground)

    def _observe_foreground(self, exchange, selection) -> ObservedForeground:
        """Handle wire refusal promptly without letting success move a read tick."""
        while True:
            tick = monotonic() + _STARTUP_TICK_SECONDS
            if not exchange.done.is_set():
                exchange.done.wait(_STARTUP_TICK_SECONDS)
            self.check_startup()
            self._shutdown.wait(max(0.0, tick - monotonic()))
            self.check_startup()
            try:
                matched = self._read_startup_foreground(
                    f"{selection.attempt_id}/observe/{uuid4().hex}"
                )
            except Exception as error:
                with self._lifecycle:
                    self.check_startup()
                    raise self._halt(
                        {"code": "foreground_read_failed"}, exchange.reply
                    ) from error
            with self._lifecycle:
                if matched:
                    self._observed = ObservedForeground(selection)
                self.check_startup()
                if self._observed is not None:
                    return self._observed

    def _read_startup_foreground(self, invocation: str) -> bool:
        """Observe one tick on the held reader without changing readiness."""
        with self._lifecycle:
            if self._stopped or self._foreground is None:
                raise RuntimeError("No active foreground startup selection")
            adapter, handle, context = self._startup_reader
            selection = self._foreground
        return read_foreground(adapter, handle, context, invocation, selection)

    def observe_startup_outcomes(
        self, pins: StartupReadPins
    ) -> StartupOutcomeObservation | None:
        """Take one downstream read tick on the held startup port; never publish Ready."""
        self.check_startup()
        observed = self._observed
        if observed is None:
            return None
        try:
            outcome = read_startup_outcomes(
                self._startup_reader,
                f"{observed.selection.attempt_id}/outcomes/{uuid4().hex}",
                observed.selection,
                pins,
                check_active=self.check_startup,
            )
        except Exception as error:
            with self._lifecycle:
                self.check_startup()
                reply = (
                    None if self._exchange is None else self._exchange.reply
                )
                raise self._halt(
                    {
                        "code": "startup_outcome_read_failed",
                        "message": str(error),
                    },
                    reply,
                ) from error
        self.check_startup()
        return outcome

    def observe_formal_work(
        self, invocation: str
    ) -> tuple[ProjectFormalTrigger, ...]:
        """Read EP15 on the held C201 port without starting any builder or marking Ready."""
        self.check_startup()
        admission = self.admission
        adapter, _, grant = self._startup_reader
        if (
            adapter._path != admission.socket_path
            or grant.target != admission.writer.target
        ):
            raise ValueError(
                "Formal work reader differs from the admitted Project port"
            )
        scope = admission.scope
        selected = ProjectReadBinding(
            scope.project,
            scope.runtime,
            scope.instance_id,
            admission.writer.database,
            admission.writer.storage_id,
            admission.server_instance,
        )
        triggers = read_pending_formal_work(
            self._startup_reader, selected, invocation
        )
        self.check_startup()
        return triggers

    def bind_lifecycle(self):
        with self._lifecycle:
            if self.readiness is None or self._tools is None:
                raise RuntimeError(
                    "Atomic Project is not Ready for tool calls"
                )
            return self._tools

    def stop(self):
        with self._lifecycle:
            if self._stopped:
                if self._stop_error is not None:
                    raise self._stop_error
                return
            self._stopped = True
            self._publication = self._tools = None
            try:
                try:
                    self._owner.stop()
                finally:
                    self._remove_registration()
            except Exception as error:
                self.uncertain = True
                self._stop_error = RuntimeError(
                    "Atomic Project stop not confirmed"
                )
                raise self._stop_error from error

    def _remove_registration(self):
        if self._exchange is None:
            return
        self._exchange.close()
        reply = self._exchange.reply
        if reply is not None and reply.not_dispatched:
            return
        selection = self._foreground
        assert selection is not None
        if reply is None or reply.registration != {
            "project": self.staging.binding,
            "attempt_id": selection.attempt_id,
        }:
            raise RuntimeError("C211 registration settlement unknown")
        removal = _loader_replies.stop_loaders(
            self.staging.child.address,
            self.staging.binding,
            selection.attempt_id,
            f"stop-{uuid4().hex}",
        )
        if removal.removal is None:
            raise RuntimeError("C211 removal settlement not confirmed")

    def _exit(self, _type, error, _traceback):
        try:
            self.stop()
        except RuntimeError as cleanup:
            if error is None:
                raise
            error.add_note(str(cleanup))


@contextmanager
def atomic_resident_projects(owners, address, *, shutdown=None):
    """One shared C211, with the admitted verified projection for each Project."""
    if not owners:
        raise ValueError("Atomic startup requires admitted Project owners")
    bindings = {
        (o.admission.socket_path, o.admission.server_instance) for o in owners
    }
    if len(bindings) != 1:
        raise ValueError(
            "Atomic Projects require one admitted shared C202 server"
        )
    ((socket, server),) = bindings
    prepared = [owner.prepare_atomic_loader() for owner in owners]
    watcher = uuid4().hex
    launch_id = uuid4().hex
    roster = {
        "launch_id": launch_id,
        "watcher_id": watcher,
        "server_instance": server,
        "c202_socket": str(socket),
        "projects": [row for row, _ in prepared],
    }
    with launch_loader(address, roster) as child, ExitStack() as stops:
        residents = []
        for owner, (row, startup_reader), writer in zip(
            owners, prepared, child.writer_ids, strict=True
        ):
            staging = ResidentStaging(
                child, _binding(owner, row, watcher), writer
            )
            identity = {
                name: row["projection"][name] for name in ("model", "artifact")
            }
            resident = AtomicResidentProject(
                owner,
                staging,
                identity,
                startup_id=launch_id,
                startup_reader=startup_reader,
                shutdown=shutdown,
            )
            stops.push(resident._exit)
            residents.append(resident)
        yield tuple(residents)
