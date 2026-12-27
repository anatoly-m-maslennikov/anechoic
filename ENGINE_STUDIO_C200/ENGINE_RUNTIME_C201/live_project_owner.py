"""Single-use C201 Project staging context and legacy native fixture owner."""

from abc import ABC, abstractmethod
from threading import RLock
from typing import Generic, TypeVar
from uuid import uuid4

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    C209Adapter,
    Connection,
    DatabaseOutcomeUnknown,
)

from ..LIBRARIES.schema_setup.schema_setup__shared import (
    OWNED_TABLES,
    OwnerSetupReceipt,
)
from ..SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    PipelineReply,
)
from . import _c202_process
from ._live_admission import (
    BoundProjectAdmission,
    LiveProjectAdmission,
    _AdapterCredential,
)
from ._staging_binding import ProjectStagingBinding, identifier
from .project_staging_runtime import ProjectStagingRuntime

ServerUnavailable = _c202_process.ServerUnavailable
Admission = TypeVar("Admission", BoundProjectAdmission, LiveProjectAdmission)


class StartupUncertain(RuntimeError):
    """A provision may have committed; no automatic reopen/retry is safe."""


class _ProjectContext(ABC, Generic[Admission]):
    def __init__(self, admission: Admission, *, watcher_factory=None):
        admission.verify()
        self.admission = admission
        self._watcher_factory = watcher_factory
        self.staging = None
        self._started = False
        self._stopped = False
        self._lifecycle = RLock()
        self.uncertain = False

    def _adapter(self, context):
        selected = self.admission
        credential = _AdapterCredential(
            socket_path=selected.socket_path,
            instance_id=selected.scope.instance_id,
            component="C209",
            token=selected.c209_bearer,
            operations=(
                "create_database",
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        )
        return C209Adapter(
            selected.socket_path,
            context,
            credential=credential,
            server_instance=selected.server_instance,
        )

    @abstractmethod
    def _alive(self) -> None:
        """Raise if the bound server is unavailable."""

    @abstractmethod
    def _start_database(self):
        """Confirm the server is available before any Project dispatch."""

    def start(self, mode, attempt_id, generation) -> PipelineReply:
        with self._lifecycle:
            return self._start(mode, attempt_id, generation)

    def _install_loader_catalog(self, adapter, writer, mode):
        invocation = "loader-setup-" + uuid4().hex
        install = self.admission.catalog
        if not callable(install):
            raise RuntimeError("C211 catalog installer was not admitted")
        settled = install(adapter, writer, mode, invocation)
        if (
            not isinstance(settled, OwnerSetupReceipt)
            or settled.owner != "C211"
            or settled.basis != self.admission.catalog_basis
            or settled.writer != writer
            or settled.writer.original_component != "C211"
            or set(settled.tables) != OWNED_TABLES["C211"]
            or len(settled.tables) != len(OWNED_TABLES["C211"])
            or settled.transaction_id != f"{invocation}/schema"
            or not settled.commit_id
        ):
            raise RuntimeError(
                "C211 catalog setup did not return the expected owner receipt"
            )
        return settled

    def _prepare_database_for_loader(self, mode) -> tuple[C209Adapter, Connection]:
        selected = self.admission
        self._alive()
        if mode == "fresh":
            self._adapter(selected.create).provision_database(
                "create-" + uuid4().hex
            )
        self._alive()
        writer_adapter = self._adapter(selected.writer)
        writer = writer_adapter.open_write("writer-" + uuid4().hex)
        self._alive()
        self._install_loader_catalog(writer_adapter, writer, mode)
        self._alive()
        return writer_adapter, writer

    def _prepare_staging(self, mode, attempt_id, generation):
        selected = self.admission
        writer_adapter, writer = self._prepare_database_for_loader(mode)
        binding = ProjectStagingBinding(
            selected.project_root,
            selected.control_root,
            selected.scope,
            writer_adapter,
            writer,
            selected.statement,
            selected.batch,
            project_declaration=selected.project_declaration,
        )
        binding.verify()
        self._alive()
        self.staging = ProjectStagingRuntime(
            binding, _watcher_factory=self._watcher_factory
        )
        result = self.staging.start(attempt_id, generation)
        self._alive()
        return result

    def _start(self, mode, attempt_id, generation) -> PipelineReply:
        if self._started or self._stopped:
            raise RuntimeError("This private C201 owner is single-use")
        self._started = True
        selected = self.admission
        selected.verify()
        if mode not in ("fresh", "reopen"):
            raise ValueError("Explicit startup mode required")
        if not identifier(attempt_id) or not identifier(generation):
            raise ValueError("Invalid staging identity")
        try:
            self._start_database()
            return self._prepare_staging(mode, attempt_id, generation)
        except DatabaseOutcomeUnknown as error:
            self.uncertain = True
            raise StartupUncertain(
                "C202 startup write outcome unknown; no automatic replay"
            ) from error
        except BaseException:
            if self.staging is None or not self.staging.status.active:
                self.stop()
            raise

    def poll(self, attempt_id, generation, timeout: float | None = None):
        with self._lifecycle:
            if self._stopped or self.staging is None:
                raise RuntimeError("No active staging owner")
            self._alive()
            return self.staging.poll(attempt_id, generation, timeout)

    def stop(self):
        with self._lifecycle:
            return self._stop()

    def _stop(self):
        if self._stopped:
            return self.staging.status if self.staging is not None else None
        if self.staging is not None:
            status = self.staging.stop()
        else:
            status = None
        self._stopped = True
        return status


class LiveProjectOwner(_ProjectContext[LiveProjectAdmission]):
    """Legacy source fixtures retain an individually launched C202."""

    def __init__(
        self, admission: LiveProjectAdmission, *, watcher_factory=None
    ):
        super().__init__(admission, watcher_factory=watcher_factory)
        self.process = None

    def _alive(self):
        _c202_process.require_alive(self.process)

    def _health(self):
        selected = self.admission
        _c202_process.await_health(
            self.process,
            selected.socket_path,
            selected.server_instance,
            selected.runtime_token,
        )

    def _await_health(self):
        self._alive()
        self._health()
        self._alive()

    def _start_database(self):
        selected = self.admission
        self.process = _c202_process.launch(
            selected.binary,
            selected.socket_path,
            selected.grant_file,
            selected.environment,
            selected.runtime_token,
        )
        self._await_health()

    def _stop(self):
        was_stopped = self._stopped
        status = super()._stop()
        if not was_stopped and self.process is not None:
            try:
                _c202_process.stop(self.process)
            except BaseException:
                self._stopped = False
                raise
        return status
