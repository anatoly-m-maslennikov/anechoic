"""Single-use C201 Project staging context and legacy native fixture owner."""

import json
from abc import abstractmethod
from dataclasses import field
from pathlib import Path

from pydantic import InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    DatabaseOutcomeUnknown,
)

from ....SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    PipelineReply,
    Scope,
)
from ... import _c202_process
from ..._live_admission import _PRIVATE_RECORD, _AdmissionChecks
from ..._project_startup_basis import (
    Admission,
    ProjectDatabaseSetup,
    StartupUncertain,
)
from ..._staging_binding import identifier
from ..project_staging_runtime__shared import ProjectStagingRuntime
from ..staging_binding.staging_binding__shared import ProjectStagingBinding

ServerUnavailable = _c202_process.ServerUnavailable


@dataclass(frozen=True, config=_PRIVATE_RECORD)
class LiveProjectAdmission(_AdmissionChecks):
    """Legacy source-fixture admission with its own native child."""

    project_root: Path
    control_root: Path
    database_path: Path
    scope: Scope
    binary: Path
    socket_path: Path
    grant_file: Path
    server_instance: str
    runtime_token: str = field(repr=False)
    c209_bearer: str = field(repr=False)
    create: AdmissionContext
    writer: AdmissionContext
    statement: AdmissionContext
    batch: BatchAdmissionContext
    catalog: object
    environment: InstanceOf[dict] = field(repr=False)
    catalog_basis: str
    project_declaration: Path | None = None

    def verify(self):
        super().verify()
        if (
            self.socket_path.exists()
            or not self.binary.is_absolute()
            or not self.binary.is_file()
            or not self.grant_file.is_file()
            or self.grant_file.is_symlink()
            or self.grant_file.stat().st_mode & 0o077
            or len(self.runtime_token) < 32
            or not all(
                c.isascii() and (c.isalnum() or c in "-_")
                for c in self.runtime_token
            )
        ):
            raise ValueError(
                "Invalid private C202 fixture launch configuration"
            )
        try:
            config = json.loads(self.grant_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(
                "Cannot read the issued fixture configuration"
            ) from error
        self.verify_grants(config)


class _ProjectContext(ProjectDatabaseSetup[Admission]):
    def __init__(self, admission: Admission, *, watcher_factory=None):
        super().__init__(admission)
        self._watcher_factory = watcher_factory
        self.staging = None

    @abstractmethod
    def _start_database(self):
        """Confirm the server is available before any Project dispatch."""

    def start(self, mode, attempt_id, generation) -> PipelineReply:
        with self._lifecycle:
            return self._start(mode, attempt_id, generation)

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
