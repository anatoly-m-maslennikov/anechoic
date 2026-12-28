"""Private C221 startup verification; not a tool endpoint or host handoff.

Read the issued attempt without filtering status or any of its basis. Compare
it with the current singleton and installed Model in the same SQL snapshot.
"""

import json
from pathlib import Path
from uuid import uuid4

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    C209Adapter,
    Connection,
)

_OUTCOME = """
SELECT a.instance_id, a.attempt_id, a.status, a.input_basis::VARCHAR AS input_basis,
       p.basis AS structure_basis, p.model_basis, p.identity_basis,
       json_extract_string(p.identity, '$.source') AS project_source,
       (SELECT CASE WHEN count(*) = 1 AND min(basis) = p.model_basis
                    THEN min(sha256(model::VARCHAR)) END FROM canon.mrt_model) AS model_digest
FROM canon.ops_structure_attempts a
LEFT JOIN canon.mrt_project p ON p.singleton
WHERE a.instance_id = ? AND a.attempt_id = ? AND a.processor = 'structure'
"""
_COLUMNS = (
    "instance_id",
    "attempt_id",
    "status",
    "input_basis",
    "structure_basis",
    "model_basis",
    "identity_basis",
    "project_source",
    "model_digest",
)
_BASIS_KEYS = (
    "foreground_attempt",
    "generation",
    "canonical_model",
    "canonical_artifact",
    "model",
    "artifact",
    "publication",
    "identity_basis",
)


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class _SettledStructure:
    """Already checked C214 outcome and admitted target, not a write reply."""

    project_root: Path
    control_root: Path
    database_path: Path
    project: str
    runtime: str
    instance_id: str
    database: str
    storage_id: str
    server_instance: str
    attempt_id: str
    structure_basis: str
    foreground_attempt: str
    generation: str
    canonical_model: str
    canonical_artifact: str
    model: str
    artifact: str
    publication: str
    identity_basis: str

    def input_basis(self):
        return {key: getattr(self, key) for key in _BASIS_KEYS}


def _open_verified_reader(
    admission,
    adapter: C209Adapter,
    read: AdmissionContext,
    settled: _SettledStructure,
) -> Connection:
    """Once the host has checked exact persisted C214 settlement, recheck as C221.

    This private operation neither publishes a port nor authorizes a startup call.
    """
    if type(settled) is not _SettledStructure or not all(
        isinstance(value, str) and value.strip()
        for value in (
            settled.attempt_id,
            settled.structure_basis,
            *settled.input_basis().values(),
        )
    ):
        raise ValueError("C221 requires exact settled C214 startup evidence")

    opening = adapter._context
    declaration = admission.project_declaration
    if (
        type(opening) is not AdmissionContext
        or type(read) is not AdmissionContext
        or opening.original_component != "C221"
        or opening.operation != "open_read"
        or read.operation != "read_sql"
        or read.authority_ref == opening.authority_ref
        or (opening.project, opening.runtime, opening.instance_id)
        != (
            admission.scope.project,
            admission.scope.runtime,
            admission.scope.instance_id,
        )
        or (
            opening.project,
            opening.runtime,
            opening.instance_id,
            opening.database,
            opening.storage_id,
        )
        != (
            settled.project,
            settled.runtime,
            settled.instance_id,
            settled.database,
            settled.storage_id,
        )
        or adapter._path != admission.socket_path
        or adapter._server_instance != admission.server_instance
        or settled.server_instance != admission.server_instance
        or (settled.project_root, settled.control_root, settled.database_path)
        != (
            admission.project_root,
            admission.control_root,
            admission.database_path,
        )
        or declaration is None
        or not admission.project_root.is_absolute()
        or declaration.parent != admission.project_root
        or admission.control_root.parent != admission.project_root
    ):
        raise ValueError("Expected the issued C221 Project read binding")
    adapter._execute_context(read)

    invocation = f"C221-startup-{uuid4().hex}"
    handle = adapter.open_read(f"{invocation}/open")
    data = adapter.read_sql(
        handle,
        f"{invocation}/verify",
        _OUTCOME,
        (opening.instance_id, settled.attempt_id),
        context=read,
    )["data"]

    if tuple(data["column_names"]) != _COLUMNS or len(data["rows"]) != 1:
        raise ValueError(
            "Expected one exact committed C214 startup row for C221"
        )
    (
        instance,
        attempt,
        status,
        basis,
        structure,
        model,
        identity,
        source,
        digest,
    ) = data["rows"][0]
    if (
        (instance, attempt, status)
        != (opening.instance_id, settled.attempt_id, "committed")
        or (structure, model, identity)
        != (settled.structure_basis, settled.model, settled.identity_basis)
        or source != str(declaration)
        or digest != settled.model
        or not _matches_input_basis(basis, settled)
    ):
        raise ValueError(
            "C221 read does not match the committed C214 startup basis"
        )
    return handle


def _matches_input_basis(raw, settled):
    if not isinstance(raw, str):
        return False
    try:
        actual = json.loads(raw, object_pairs_hook=tuple)
    except ValueError, RecursionError:
        return False
    return isinstance(actual, tuple) and sorted(
        actual, key=lambda pair: pair[0]
    ) == sorted(settled.input_basis().items())
