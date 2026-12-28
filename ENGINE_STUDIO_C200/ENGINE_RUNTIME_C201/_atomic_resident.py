"""C201's foreground owner for the single atomic staging/publication receipt."""

from contextlib import ExitStack, contextmanager
from threading import RLock
from uuid import uuid4

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._c202_process import ServerUnavailable
from ._loader_launch import launch_loader
from ._resident_staging import ResidentStaging, _binding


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

    def __init__(self, owner, staging, projection):
        self._owner = owner
        self.staging = staging
        self._projection = projection.copy()
        self._lifecycle = RLock()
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
            instance = self.admission.scope.instance_id
            attempt, generation = f"start-{instance}", f"generation-{instance}"
            reply = self.staging.start(
                attempt, generation, projection=self._projection
            )
            if reply.stage is None:
                self.uncertain = reply.registration_settlement == "unknown"
                return reply
            self._publication = AtomicPublication(
                AtomicStageSelection(attempt, generation),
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
    rows = [owner.prepare_atomic_loader() for owner in owners]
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
        for owner, row, writer in zip(
            owners, rows, child.writer_ids, strict=True
        ):
            staging = ResidentStaging(
                child, _binding(owner, row, watcher), writer
            )
            identity = {
                name: row["projection"][name] for name in ("model", "artifact")
            }
            resident = AtomicResidentProject(owner, staging, identity)
            stops.callback(resident.stop)
            residents.append(resident)
        yield tuple(residents)
