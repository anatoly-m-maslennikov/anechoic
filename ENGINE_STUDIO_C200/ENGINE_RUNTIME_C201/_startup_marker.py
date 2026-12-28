"""Read the exact EP11 foreground marker on the admitted C201 connection."""

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    C209Adapter,
    Connection,
)

_SCOPE = ("project", "runtime", "instance_id", "database", "storage_id")
READ_FOREGROUND = (
    "SELECT status, attempt_id, generation, startup_id, project_id, runtime_id, instance_id, "
    "database_id, storage_id, server_instance, model_sha256, artifact_sha256, stage_transaction_id "
    "FROM anechoic_loader.stg_ops_load_attempts WHERE attempt_id = ?"
)
_COLUMNS = (
    READ_FOREGROUND.partition(" FROM ")[0].removeprefix("SELECT ").split(", ")
)


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class ForegroundSelection:
    project: str
    runtime: str
    instance_id: str
    database: str
    storage_id: str
    server_instance: str
    startup_id: str
    attempt_id: str
    generation: str
    model_sha256: str
    artifact_sha256: str

    def committed_row(self):
        return [
            "done",
            self.attempt_id,
            self.generation,
            self.startup_id,
            self.project,
            self.runtime,
            self.instance_id,
            self.database,
            self.storage_id,
            self.server_instance,
            self.model_sha256,
            self.artifact_sha256,
            f"{self.attempt_id}/stage",
        ]


def _foreground_row(data) -> list | None:
    if not isinstance(data, dict) or data.get("column_names") != _COLUMNS:
        raise ValueError("Unexpected startup result columns")
    rows = data.get("rows")
    if not isinstance(rows, list) or len(rows) > 1:
        raise ValueError("Expected at most one load attempt row")
    if not rows:
        return None
    row = rows[0]
    if not isinstance(row, list) or len(row) != len(_COLUMNS):
        raise ValueError("Incomplete startup marker row")
    return row


def decode_foreground(data, expected: ForegroundSelection) -> bool:
    """Return pending only for absence or an ordinary marker-free attempt."""
    row = _foreground_row(data)
    if row is None:
        return False
    if row == expected.committed_row():
        return True
    status, attempt, generation, *marker = row
    ordinary_attempt = (
        status in ("started", "failed") and generation is None
    ) or (status == "done" and isinstance(generation, str))
    if (
        ordinary_attempt
        and attempt == expected.attempt_id
        and marker == [None] * (len(_COLUMNS) - 3)
    ):
        return False
    raise ValueError("Incomplete or unmatched startup foreground marker")


def read_foreground(
    adapter: C209Adapter,
    handle: Connection,
    context: AdmissionContext,
    invocation: str,
    expected: ForegroundSelection,
) -> bool:
    """One correlated RO read. True proves foreground completion, not Ready."""
    if (
        handle.original_component != "C201"
        or context.original_component != "C201"
        or context.operation != "read_sql"
        or adapter._server_instance != expected.server_instance
        or any(
            getattr(handle, field) != getattr(expected, field)
            for field in _SCOPE
        )
    ):
        raise ValueError(
            "Startup read does not match the admitted C201 database"
        )
    reply = adapter.read_sql(
        handle,
        invocation,
        READ_FOREGROUND,
        [expected.attempt_id],
        context=context,
    )
    return decode_foreground(reply["data"], expected)
