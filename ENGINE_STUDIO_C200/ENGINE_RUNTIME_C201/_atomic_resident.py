"""C201's single-dispatch Canonical startup over the resident C211."""

from contextlib import ExitStack, contextmanager
from threading import Event, RLock
from uuid import uuid4

from ._c202_process import ServerUnavailable
from ._loader_launch import launch_loader
from ._resident_staging import ResidentStaging, _binding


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

    def start(self) -> None:
        """Return Unit only once the ordinary atomic EP38 reply settles."""
        with self._lifecycle:
            if self.staging.attempt is not None:
                raise RuntimeError("Project foreground startup is single-use")
            self._require_active()
            instance = self.admission.scope.instance_id
            try:
                reply = self.staging.start(
                    f"start-{instance}",
                    f"generation-{instance}",
                    projection=self._projection,
                )
            except Exception as error:
                self.uncertain = True
                raise self._halt({"code": "start_outcome_unknown"}) from error
            if reply.error is not None:
                raise self._halt(reply.error, reply)
            if reply.stage is None or reply.registration is None:
                self.uncertain = True
                raise self._halt({"code": "start_outcome_unknown"}, reply)
            self._require_active()

    def bind_lifecycle(self):
        """Bind the existing owner ports after startup returns successfully."""
        with self._lifecycle:
            self._require_active()
            if (
                self.staging.started is None
                or self.staging.started.stage is None
            ):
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
    identities = [_projection_identity(row) for row in prepared]
    watcher = uuid4().hex
    roster = {
        "launch_id": uuid4().hex,
        "watcher_id": watcher,
        "server_instance": server,
        "c202_socket": str(socket),
        "projects": prepared,
    }
    with launch_loader(address, roster) as child, ExitStack() as stops:
        residents = []
        for owner, row, writer, identity in zip(
            owners, prepared, child.writer_ids, identities, strict=True
        ):
            staging = ResidentStaging(
                child, _binding(owner, row, watcher), writer
            )
            resident = AtomicResidentProject(
                owner, staging, identity, shutdown=shutdown
            )
            stops.push(resident._exit)
            residents.append(resident)
        yield tuple(residents)
