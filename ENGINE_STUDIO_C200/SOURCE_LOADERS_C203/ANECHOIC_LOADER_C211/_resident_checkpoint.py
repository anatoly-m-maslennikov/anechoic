"""Read one checkpoint and its retained STG predecessor on the issued DB."""

from dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    C209Adapter,
    Connection,
)

from ._checkpoint import Basis
from ._checkpoint_sql import ROWS_JSON
from ._file_capture import CheckpointInput, FileCapture

_READ = (
    "WITH latest AS (SELECT generation, generation_no FROM anechoic_loader.stg_ops_load_attempts "  # noqa: S608 - static checkpoint query
    "WHERE status='done' ORDER BY generation_no DESC LIMIT 1) "
    "SELECT (SELECT generation FROM latest), (SELECT generation_no FROM latest), "
    "(SELECT coalesce(max(generation_no),0)+1 FROM anechoic_loader.stg_ops_load_attempts), "
    "NOT EXISTS(SELECT 1 FROM anechoic_loader.stg_ops_load_attempts WHERE status='started') "
    "AND NOT EXISTS(SELECT 1 FROM anechoic_loader.stg_ops_load_attempts a, latest l "
    "WHERE a.generation_no=l.generation_no AND (NOT a.retained OR a.generation IS NULL)), "
    + ROWS_JSON
)


@dataclass(frozen=True, slots=True)
class CheckpointReader:
    adapter: C209Adapter
    connection: Connection
    grant: AdmissionContext
    prefix: str
    trust_file_versions: bool | None = False

    def verify(self, project):
        binding = (
            "project",
            "runtime",
            "instance_id",
            "database",
            "storage_id",
            "original_component",
        )
        if (
            len(project.admission.roots) != 1
            or project.admission.roots != (project.folder,)
            or project.admission.project_declaration is not None
            or project.projection is not None
            or not self.prefix
            or any(char in self.prefix for char in "/\\\0")
            or self.adapter._server_instance != project.server_instance
            or self.grant.operation != "read_sql"
            or any(
                getattr(port, key) != getattr(project.writer, key)
                for port in (self.connection, self.grant)
                for key in binding
            )
        ):
            raise ValueError(
                "C211 checkpoint admission differs from the issued raw STG writer"
            )
        self.adapter._check_handle(self.connection, "RO")
        self.adapter._execute_context(self.grant)

    def read(self, project, invocation):
        self.verify(project)
        reply = self.adapter.read_sql(
            self.connection,
            invocation + "/checkpoint",
            _READ,
            context=self.grant,
        )
        try:
            ((previous, number, next_number, settled, rows),) = reply["data"][
                "rows"
            ]
        except (KeyError, ValueError, TypeError) as error:
            raise OSError(
                "Incomplete C211 retained checkpoint evidence"
            ) from error
        if (
            not isinstance(rows, str)
            or settled is not True
            or type(next_number) is not int
        ):
            raise OSError("C211 retained STG state has not settled")
        if (
            previous is None
            and (number is not None or next_number != 1 or rows != "[]")
        ) or (
            previous is not None
            and (
                not isinstance(previous, str)
                or not previous
                or type(number) is not int
                or number <= 0
                or next_number != number + 1
            )
        ):
            raise OSError("C211 retained checkpoint has no exact predecessor")
        basis = Basis(
            project.admission.scope.project, project.folder, "", self.prefix, 1
        )
        capture = FileCapture(
            project.admission,
            raw_markdown=True,
            checkpoint=CheckpointInput(
                basis,
                number,
                next_number,
                None,
                self.trust_file_versions,
                rows,
            ),
        )
        return previous, capture
