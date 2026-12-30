"""C201's single-dispatch Canonical startup over the resident C211."""

from contextlib import ExitStack, contextmanager, suppress
from threading import Event, RLock
from uuid import uuid4

from ..LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    DatabaseOutcomeUnknown,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_catchup import (
    ForegroundTarget,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
    PublicationReceipt,
)
from ._c202_process import ServerUnavailable
from ._loader_launch import launch_loader
from ._loader_replies import LoaderStart, RawStart
from ._resident_staging import ResidentStaging, _binding
from .packaged_admission import PreparedRawLaunch
from .startup_diagnostics import LOGGER


class ForegroundStartupError(RuntimeError):
    """A terminal startup signal, with any independently confirmed effects."""

    def __init__(self, error, *, confirmed_effects=()):
        self.error = error
        self.code = error["code"]
        self.confirmed_effects = confirmed_effects
        super().__init__(f"Foreground startup ended: {self.code}")


class AtomicResidentProject:
    """Start once with the already admitted Canonical program and writer."""

    def __init__(self, owner, staging, projection, *, shutdown=None):
        self._owner = owner
        self.staging = staging
        self._projection = projection.copy()
        self._shutdown = Event() if shutdown is None else shutdown
        self._lifecycle = RLock()
        self._failure: ForegroundStartupError | None = None
        self._stop_error: RuntimeError | None = None
        self._binding_attempted = False
        self._foreground_confirmed = False
        self._stopped = False
        self.uncertain = False

    @property
    def admission(self):
        return self._owner.admission

    @property
    def model_basis(self) -> str:
        return self._projection["model"]

    @property
    def committed_model_image(self):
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
        )
        return self._failure

    def _require_active(self):
        if self._failure is not None:
            raise self._failure
        reply = self.staging.started
        if self._stopped or self._shutdown.is_set():
            raise self._halt({"code": "startup_stopped"}, reply)
        try:
            self._owner._alive()
            self.staging.require_alive()
        except ServerUnavailable as error:
            raise self._halt(
                {"code": "startup_service_unavailable"}, reply
            ) from error

    def _start_staging(self, attempt, generation):
        return self.staging.start(
            attempt, generation, projection=self._projection
        )

    def _confirm_publication(self, attempt, generation, reply):
        """Legacy combined settlement already includes projection."""

    def start(self) -> None:
        """Return Unit only once the ordinary atomic EP38 reply settles."""
        with self._lifecycle:
            if self.staging.attempt is not None:
                raise RuntimeError("Project foreground startup is single-use")
            self._require_active()
            instance = self.admission.scope.instance_id
            attempt, generation = f"start-{instance}", f"generation-{instance}"
            try:
                reply = self._start_staging(attempt, generation)
            except Exception as error:
                self.uncertain = True
                raise self._halt({"code": "start_outcome_unknown"}) from error
            if reply.error is not None:
                raise self._halt(reply.error, reply)
            if reply.stage is None or reply.registration is None:
                self.uncertain = True
                raise self._halt({"code": "start_outcome_unknown"}, reply)
            self._require_active()
            self._confirm_publication(attempt, generation, reply)
            self._require_active()
            self._foreground_confirmed = True

    def _can_report_ready(self):
        if (
            not self._foreground_confirmed
            or self._stopped
            or self._failure is not None
            or self._shutdown.is_set()
        ):
            return False
        try:
            self._owner._alive()
            self.staging.require_alive()
        except ServerUnavailable:
            return False
        return True

    @property
    def readiness(self) -> LoaderStart | PublicationReceipt | None:
        with self._lifecycle:
            return self.staging.started if self._can_report_ready() else None

    def advance_publication(self) -> PublicationReceipt | None:
        """The combined compatibility path has no separate C217 cursor."""
        return None

    def _ready_to_bind(self):
        return self.readiness is not None

    def bind_lifecycle(self):
        """Bind the existing owner ports after startup returns successfully."""
        with self._lifecycle:
            self._require_active()
            if not self._ready_to_bind():
                raise RuntimeError("Project startup has not settled")
            if self._binding_attempted:
                raise RuntimeError("Project tool binding is single-use")
            self._binding_attempted = True
            tools = self._owner.bind_atomic_tools(self)
            self._require_active()
            return tools

    def stop(self):
        with self._lifecycle:
            if self._stopped:
                if self._stop_error is not None:
                    raise self._stop_error
                return
            self._stopped = True
            try:
                try:
                    self._owner.stop()
                finally:
                    removal = self.staging.stop(f"stop-{uuid4().hex}")
                    if removal is not None and removal.removal is None:
                        raise RuntimeError(
                            "C211 removal settlement not confirmed"
                        )
            except Exception as error:
                self.uncertain = True
                self._stop_error = RuntimeError(
                    "Atomic Project stop not confirmed"
                )
                raise self._stop_error from error

    def _exit(self, _type, error, _traceback):
        try:
            self.stop()
        except RuntimeError as cleanup:
            if error is None:
                raise
            error.add_note(str(cleanup))


class RawResidentProject(AtomicResidentProject):
    """Ordinary startup requires separate C211 and C217 settlements."""

    def __init__(
        self, owner, staging, prepared: PreparedRawLaunch, *, shutdown=None
    ):
        program = prepared.lane.program
        super().__init__(
            owner,
            staging,
            {
                "model": program.model_digest,
                "artifact": program.artifact_digest,
            },
            shutdown=shutdown,
        )
        self._raw = prepared
        self._publication = None
        self._paused = False

    def _start_staging(self, attempt, generation):
        return self.staging.start(
            attempt, generation, raw=RawStart(self._raw.predecessor)
        )

    def _confirm_publication(self, attempt, generation, reply):
        try:
            publication = self._raw.lane.through(
                ForegroundTarget(attempt, generation)
            )
            if not self._raw.lane.marker_confirmed(publication):
                raise DatabaseOutcomeUnknown(
                    "Missing exact C217 foreground marker"
                )
        except Exception as error:
            self.uncertain |= isinstance(error, DatabaseOutcomeUnknown)
            code = (
                "publication_outcome_unknown"
                if self.uncertain
                else "publication_refused"
            )
            raise self._halt({"code": code}, reply) from error
        self._publication = publication

    @property
    def readiness(self) -> PublicationReceipt | None:
        with self._lifecycle:
            return (
                self._publication
                if not self._paused and self._can_report_ready()
                else None
            )

    @property
    def committed_model_image(self):
        if self.readiness is None:
            raise ValueError("Project has no Ready raw publication")
        return super().committed_model_image

    def advance_publication(self):
        with self._lifecycle:
            if (
                self._publication is None
                or self._paused
                or self._stopped
                or self._shutdown.is_set()
            ):
                return None
            self._require_active()
            try:
                publication = self._raw.lane.advance()
                if (
                    publication is not None
                    and not self._raw.lane.marker_confirmed(publication)
                ):
                    raise DatabaseOutcomeUnknown(
                        "Missing exact C217 continuous marker"
                    )
            except Exception as error:
                # A failed publication pauses only this project's lane. Never replay its send.
                self._paused = True
                self.uncertain |= isinstance(error, DatabaseOutcomeUnknown)
                with suppress(Exception):
                    LOGGER.error(
                        "C217 continuous publication paused",
                        extra={
                            "component": "C217",
                            "event": "publication_paused",
                            "project_prefix": self.admission.scope.project,
                            "correlation_id": self.admission.scope.instance_id,
                            "reason": "unknown"
                            if self.uncertain
                            else "refused",
                        },
                    )
                return None
            if publication is not None:
                self._publication = publication
            return publication


def _projection_identity(row: dict[str, object]) -> dict[str, str]:
    program = row.get("projection")
    if isinstance(program, dict):
        model, artifact = program.get("model"), program.get("artifact")
        if (
            isinstance(model, str)
            and model.strip()
            and isinstance(artifact, str)
            and artifact.strip()
        ):
            return {"model": model, "artifact": artifact}
    raise ValueError("Expected the admitted Canonical C217 projection")


@contextmanager
def atomic_resident_projects(owners, address, *, shutdown=None):
    """Launch one C211 with the already admitted Canonical Project programs."""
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
    rows = [
        plan.row if isinstance(plan, PreparedRawLaunch) else plan
        for plan in prepared
    ]
    identities = [
        None
        if isinstance(plan, PreparedRawLaunch)
        else _projection_identity(row)
        for plan, row in zip(prepared, rows, strict=True)
    ]
    watcher = uuid4().hex
    roster = {
        "launch_id": uuid4().hex,
        "watcher_id": watcher,
        "server_instance": server,
        "c202_socket": str(socket),
        "projects": rows,
    }
    with launch_loader(address, roster) as child, ExitStack() as stops:
        residents = []
        for owner, row, writer, plan, identity in zip(
            owners, rows, child.writer_ids, prepared, identities, strict=True
        ):
            staging = ResidentStaging(
                child, _binding(owner, row, watcher), writer
            )
            resident = (
                RawResidentProject(owner, staging, plan, shutdown=shutdown)
                if isinstance(plan, PreparedRawLaunch)
                else AtomicResidentProject(
                    owner,
                    staging,
                    identity,
                    shutdown=shutdown,
                )
            )
            stops.push(resident._exit)
            residents.append(resident)
        yield tuple(residents)
