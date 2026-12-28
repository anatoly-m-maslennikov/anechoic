"""C201's foreground owner for the single atomic staging/publication receipt."""

from contextlib import ExitStack, contextmanager
from threading import RLock
from uuid import uuid4

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._c202_process import ServerUnavailable
from ._loader_launch import launch_loader
from ._resident_staging import ResidentStaging, _binding
from ._startup_marker import ForegroundSelection, read_foreground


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
    """Hold the exact foreground receipt and its independently bound tool ports."""

    def __init__(
        self, owner, staging, projection, *, startup_id, startup_reader
    ):
        self._owner = owner
        self.staging = staging
        self._projection = projection.copy()
        self._startup_id = startup_id
        self._startup_reader = startup_reader
        self._lifecycle = RLock()
        self._foreground: ForegroundSelection | None = None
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
                self._owner._alive()
                self.staging.require_alive()
            except ServerUnavailable:
                return None
            return self._publication

    @property
    def committed_model_image(self):
        with self._lifecycle:
            if self.readiness is None:
                raise ValueError("Project has no Ready Model package")
            return self._owner._projection.image

    def start(self):
        """Accept one EP38 outcome, then bind independent tool owners.

        The reentrant lifecycle lock keeps provisional publication private
        to the synchronous tool binder until services can use the owner.
        """
        with self._lifecycle:
            if self._stopped:
                raise RuntimeError("No active atomic Project Runtime")
            self._owner._alive()
            self.staging.require_alive()
            scope = self.admission.scope
            instance = scope.instance_id
            selection = AtomicStageSelection(
                f"start-{instance}", f"generation-{instance}"
            )
            _, _, read = self._startup_reader
            self._foreground = ForegroundSelection(
                project=scope.project,
                runtime=scope.runtime,
                instance_id=instance,
                database=read.database,
                storage_id=read.storage_id,
                server_instance=self.admission.server_instance,
                startup_id=self._startup_id,
                attempt_id=selection.attempt_id,
                generation=selection.generation,
                model_sha256=self._projection["model"],
                artifact_sha256=self._projection["artifact"],
            )
            reply = self.staging.start(
                selection.attempt_id,
                selection.generation,
                projection=self._projection,
            )
            if reply.stage is None:
                self.uncertain = reply.registration_settlement == "unknown"
                return reply
            self._publication = AtomicPublication(
                selection,
                self._projection["model"],
                self._projection["artifact"],
                AtomicStageCommit(**reply.stage["database_commit"]),
            )
            try:
                self._tools = self._owner.bind_atomic_tools(self)
                if (
                    self._tools is None
                    or self._tools.query is None
                    or self.readiness is None
                ):
                    raise RuntimeError(
                        "Atomic Project tool binding incomplete"
                    )
            except BaseException:
                self._tools = None
                self._publication = None
                raise
            return reply

    def _read_startup_foreground(self, invocation: str) -> bool:
        """Observe one tick on the held reader without changing readiness."""
        with self._lifecycle:
            if self._stopped or self._foreground is None:
                raise RuntimeError("No active foreground startup selection")
            adapter, handle, context = self._startup_reader
            return read_foreground(
                adapter, handle, context, invocation, self._foreground
            )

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
                return
            self._stopped = True
            self._publication = self._tools = None
            removal = self.staging.stop(f"stop-{uuid4().hex}")
            if removal is not None and removal.removal is None:
                self.uncertain = True
                raise RuntimeError("Atomic Project stop not confirmed")
            self._owner.stop()


@contextmanager
def atomic_resident_projects(owners, address):
    """One shared C211, with the admitted verified projection for each Project."""
    if not owners or not all(
        callable(getattr(o, "bind_atomic_tools", None)) for o in owners
    ):
        raise ValueError(
            "Atomic startup requires admitted Project and tool owners"
        )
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
            )
            stops.callback(resident.stop)
            residents.append(resident)
        yield tuple(residents)
