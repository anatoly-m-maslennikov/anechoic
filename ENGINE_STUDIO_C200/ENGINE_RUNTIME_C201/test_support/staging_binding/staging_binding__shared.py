"""Already-admitted Project binding for the in-process staging diagnostics."""

from pathlib import Path

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
    _writer_admitted,
)

from ..._staging_binding import (
    canonical_directory,
    identifier,
    verify_project_declaration,
)


@dataclass(
    frozen=True,
    config=ConfigDict(
        strict=True, extra="forbid", arbitrary_types_allowed=True
    ),
)
class ProjectStagingBinding:
    project_root: Path
    control_root: Path
    scope: Scope
    adapter: C209Adapter
    writer: Connection
    statement_grant: AdmissionContext
    batch_grant: BatchAdmissionContext
    project_declaration: Path | None = None

    def verify(self):
        if not all(
            canonical_directory(root)
            for root in (self.project_root, self.control_root)
        ):
            raise ValueError("Expected existing canonical Project directories")
        if not self.control_root.is_relative_to(self.project_root):
            raise ValueError(
                "Control root must belong to the selected Project"
            )
        verify_project_declaration(
            self.project_root, self.control_root, self.project_declaration
        )
        scope = self.scope
        if (
            type(scope) is not Scope
            or not all(
                identifier(part)
                for part in (scope.project, scope.runtime, scope.instance_id)
            )
            or not isinstance(self.adapter, C209Adapter)
            or not _writer_admitted(
                self.writer, self.statement_grant, self.batch_grant, scope
            )
        ):
            raise ValueError("Staging scope or C209 grants do not match")
        self.adapter._check_handle(self.writer, "RW")
        self.adapter._execute_context(self.statement_grant)
        self.adapter._execute_batch_context(self.batch_grant)
