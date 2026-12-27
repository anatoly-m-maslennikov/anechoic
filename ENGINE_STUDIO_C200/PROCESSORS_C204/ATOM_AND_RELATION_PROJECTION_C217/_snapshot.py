"""Read exact retained rows and installed Model images in one native RO query."""

import json
from typing import TYPE_CHECKING

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    C209Adapter,
    Connection,
)
from ..PROJECT_MODEL_C213.committed_basis import verify_committed_basis
from ._compiler import VerifiedImage

if TYPE_CHECKING:
    from .publish_atoms_and_relations__shared import StagingSelection

_SCOPE_KEYS = ("project", "runtime", "instance_id")

READ_BASIS = """
WITH retained AS (
  SELECT attempt_id, generation, generation_no FROM anechoic_loader.stg_ops_load_attempts
  WHERE attempt_id = ? AND generation = ? AND status = 'done' AND retained
), stage AS (
  SELECT filepath AS path, filename, header::VARCHAR AS header, content::VARCHAR AS content
  FROM anechoic_loader.stg_atoms CROSS JOIN retained
  WHERE valid_from <= generation_no AND (valid_until IS NULL OR generation_no < valid_until)
)
SELECT (SELECT count(*) FROM retained),
       (SELECT min(attempt_id) FROM retained), (SELECT min(generation) FROM retained),
       coalesce((SELECT to_json(list(to_json(m) ORDER BY to_json(m)::VARCHAR)) FROM canon.mrt_model m), '[]'::JSON)::VARCHAR,
       coalesce((SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR)) FROM canon.mrt_resolved_templates t), '[]'::JSON)::VARCHAR,
       coalesce((SELECT to_json(list(stage ORDER BY path)) FROM stage), '[]'::JSON)::VARCHAR,
       (SELECT sql FROM duckdb_tables()
        WHERE database_name = current_database() AND schema_name = 'atom_processor' AND table_name = 'mrt_atoms'),
       (SELECT sql FROM duckdb_views()
        WHERE database_name = current_database() AND schema_name = 'atom_processor' AND view_name = 'mrt_current_hashes');
"""


def verify_staging_evidence(
    attempt_id: str,
    *,
    issued_writer_id: str,
    database_commit: object,
    confirmed_effects: object,
) -> dict[str, str]:
    """Check and copy already-correlated startup evidence, independently of SQL.

    The caller supplies the issued writer ID and receipts from its admitted
    startup exchange for this scope and generation. This is not settlement
    recovery or authentication of a caller-supplied writer ID.
    """

    def matches(receipt, suffix):
        if not isinstance(receipt, dict):
            return False
        token = receipt.get("commit_id")
        return (
            isinstance(token, str)
            and bool(token.strip())
            and receipt
            == {
                "connection_id": issued_writer_id,
                "transaction_id": f"{attempt_id}/{suffix}",
                "commit_id": token,
            }
        )

    if (
        not issued_writer_id.strip()
        or not isinstance(database_commit, dict)
        or not isinstance(confirmed_effects, (list, tuple))
        or len(confirmed_effects) != 2
        or not matches(confirmed_effects[0], "start")
        or not matches(confirmed_effects[1], "stage")
        or confirmed_effects[1] != database_commit
    ):
        raise ValueError(
            "Projection requires the exact foreground C211 receipt"
        )
    return dict(database_commit)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class Snapshot:
    model_rows: str
    template_rows: str
    candidates: list[object]
    table_sql: str | None
    view_sql: str | None


def read_snapshot(
    reader_adapter: C209Adapter,
    reader: Connection,
    read_context: AdmissionContext,
    invocation: str,
    selection: "StagingSelection",
    image: VerifiedImage,
) -> Snapshot:
    """Read exact retained rows and basis, without deriving writer or receipt."""
    if (
        reader.original_component != "C217"
        or read_context.operation != "read_sql"
        or any(
            getattr(reader, key) != getattr(selection, key)
            for key in _SCOPE_KEYS
        )
    ):
        raise ValueError(
            "Committed-staging selection requires the scoped C217 reader"
        )
    reply = reader_adapter.read_sql(
        reader,
        invocation,
        READ_BASIS,
        [selection.attempt_id, selection.generation],
        context=read_context,
    )
    try:
        (
            (
                count,
                attempt,
                generation,
                models,
                templates,
                sources,
                table,
                view,
            ),
        ) = reply["data"]["rows"]
        if type(count) is not int or (count, attempt, generation) != (
            1,
            selection.attempt_id,
            selection.generation,
        ):
            raise ValueError(
                "Exact foreground staging attempt is not retained"
            )
        if any(
            value is not None and not isinstance(value, str)
            for value in (table, view)
        ):
            raise ValueError("Invalid installed C217 layout metadata")
        model_rows, template_rows, candidates = map(
            json.loads, (models, templates, sources)
        )
        if not isinstance(candidates, list):
            raise TypeError("Invalid retained candidate manifest")
        verify_committed_basis(
            image.basis, image.document, model_rows, template_rows
        )
    except (TypeError, KeyError, json.JSONDecodeError) as error:
        raise ValueError("Invalid retained Model or candidate data") from error
    return Snapshot(models, templates, candidates, table, view)
