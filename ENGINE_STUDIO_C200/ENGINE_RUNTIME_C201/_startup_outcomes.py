"""C201's one-tick read of the persisted Stage 1 owner outcomes, not Ready."""

import json
from collections.abc import Callable
from dataclasses import replace

from pydantic.dataclasses import dataclass

from ._startup_marker import (
    READ_FOREGROUND,
    ForegroundSelection,
    ObservedForeground,
    StartupReader,
    decode_foreground,
    read_startup_rows,
)

READ_STARTUP_CONFIG = """
WITH foreground AS (
    SELECT CASE WHEN count(*) = 1 THEN true
      ELSE error('C213 startup foreground does not match the selected generation') END AS exact
    FROM anechoic_loader.stg_ops_load_attempts WHERE status='done' AND retained
      AND attempt_id=? AND generation=? AND startup_id=? AND project_id=? AND runtime_id=? AND instance_id=?
      AND database_id=? AND storage_id=? AND server_instance=? AND model_sha256=? AND artifact_sha256=?
      AND stage_transaction_id=? AND generation_no=(SELECT max(generation_no)
        FROM anechoic_loader.stg_ops_load_attempts WHERE status='done')
), captured AS (
WITH model AS (
  SELECT count(*) AS n, min(basis) AS basis, min(sha256(model::VARCHAR)) AS digest FROM canon.mrt_model
), declarations AS (
  SELECT "Header.Carrier.File.path" AS path, "Header.Revision.Ref ID" AS atom_ref,
         "Header.Directive.Template" AS template_id, "Header.Directive.Project Config.Viewpoint" AS viewpoint,
         "Content.Summary" AS summary, "Content.Meaning" AS meaning,
         "Content.Formal Declaration" AS formal_declaration
  FROM atom_processor.mrt_atoms
  WHERE "Header.Revision.status" = 'active'
    AND "Header.Directive.Project Config.Viewpoint" IS NOT NULL
)
SELECT CASE WHEN model.n = 1 AND model.basis = ? AND model.digest = model.basis
    AND NOT EXISTS (SELECT 1 FROM atom_processor.ops_parse_atom_issues)
    AND EXISTS (SELECT 1 FROM canon.mrt_resolved_templates WHERE basis = model.basis)
    AND NOT EXISTS (SELECT 1 FROM canon.mrt_resolved_templates WHERE basis <> model.basis)
    AND (SELECT sql FROM duckdb_tables() WHERE database_name = current_database()
         AND schema_name = 'atom_processor' AND table_name = 'mrt_atoms') = ?
    THEN coalesce((SELECT to_json(list(declarations ORDER BY path)) FROM declarations), '[]'::JSON)::VARCHAR
    ELSE error('C213 input does not match the settled C217 basis and layout') END AS roster,
  (SELECT sha256(to_json(list(to_json(t) ORDER BY id))::VARCHAR) FROM canon.mrt_resolved_templates t) AS templates
FROM model
) SELECT roster, templates FROM captured CROSS JOIN foreground WHERE exact
"""
READ_MODEL_OUTCOME = (
    "SELECT attempt_id,status,input_basis::VARCHAR AS input_basis,result_model_sha256 AS model,"
    "result_artifact_sha256 AS artifact,(SELECT CASE WHEN count(*)=1 AND min(sha256(model::VARCHAR))=min(basis) "
    "THEN min(basis) END FROM canon.mrt_model) AS installed_model FROM canon.ops_model_attempts "
    "WHERE processor='model' AND instance_id=? AND attempt_id=?"
)
READ_REPROJECTION = (
    "SELECT projection_job, foreground_attempt_id, model_sha256, artifact_sha256 "
    "FROM atom_processor.ops_startup_reprojection WHERE projection_job=?"
)
READ_STRUCTURE_OUTCOME = (
    "SELECT a.instance_id,a.attempt_id,a.status,a.input_basis::VARCHAR AS input_basis,"
    "p.basis AS structure_basis,p.model_basis,p.identity_basis FROM canon.ops_structure_attempts a "
    "LEFT JOIN canon.mrt_project p ON p.singleton WHERE a.instance_id=? AND a.attempt_id=? AND a.processor='structure'"
)


@dataclass(frozen=True, slots=True)
class CheckEmptyConfig:
    canonical_layout: str


@dataclass(frozen=True, slots=True)
class IssuedModelAttempt:
    attempt_id: str
    checked_artifact: str


@dataclass(frozen=True, slots=True)
class StartupReadPins:
    """Independent inputs; a missing pin cannot be learned from a result row."""

    model: CheckEmptyConfig | IssuedModelAttempt | None = None
    reprojection_job: str | None = None
    structure_attempt: str | None = None


@dataclass(frozen=True, slots=True)
class FinalStartupProjection:
    canonical: ForegroundSelection
    effective: ForegroundSelection
    publication: str


@dataclass(frozen=True, slots=True)
class ObservedStructure:
    attempt_id: str
    identity_basis: str
    structure_basis: str


@dataclass(frozen=True, slots=True)
class StartupOutcomeObservation:
    projection: FinalStartupProjection
    structure: ObservedStructure | None


class StartupReadError(ValueError):
    """A result cannot supply startup evidence; do not read it again."""


def _row(data: object, columns: list[str]) -> list[object] | None:
    if not isinstance(data, dict) or data.get("column_names") != columns:
        raise StartupReadError(
            f"Unexpected startup columns: {', '.join(columns)}"
        )
    rows = data.get("rows")
    if not isinstance(rows, list) or len(rows) > 1:
        raise StartupReadError("Expected at most one startup outcome row")
    if not rows:
        return None
    row = rows[0]
    if not isinstance(row, list) or len(row) != len(columns):
        raise StartupReadError("Incomplete startup outcome row")
    return row


def _input_basis(raw: object) -> dict[str, object]:
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as error:
            raise StartupReadError(
                "Invalid startup input basis JSON"
            ) from error
        if isinstance(value, dict):
            return value
    raise StartupReadError("Expected a startup input basis object")


def _source_pins(source: ForegroundSelection) -> dict[str, str]:
    return {
        "foreground_attempt": source.attempt_id,
        "generation": source.generation,
        "canonical_model": source.model_sha256,
        "canonical_artifact": source.artifact_sha256,
    }


def _settlement(status: object, owner: str) -> None:
    if status == "failed":
        raise StartupReadError(f"Startup {owner} build failed")
    if status == "unknown":
        raise StartupReadError(f"Startup {owner} settlement unknown")


def _decode_empty_config(data: object) -> None:
    row = _row(data, ["roster", "templates"])
    if row is None:
        raise StartupReadError("Expected one checked Project Config snapshot")
    roster, templates = row
    if not isinstance(roster, str):
        raise StartupReadError("Invalid Project Config roster")
    try:
        decoded = json.loads(roster)
    except json.JSONDecodeError as error:
        raise StartupReadError("Invalid Project Config roster") from error
    if (
        decoded != []
        or not isinstance(templates, str)
        or not templates.strip()
    ):
        raise StartupReadError("Cannot skip an applicable Project Model build")


def _decode_model(
    canonical: ForegroundSelection, issued: IssuedModelAttempt, data: object
) -> ForegroundSelection | None:
    row = _row(
        data,
        [
            "attempt_id",
            "status",
            "input_basis",
            "model",
            "artifact",
            "installed_model",
        ],
    )
    if row is None:
        return None
    attempt, status, raw, model, artifact, installed = row
    _settlement(status, "Model")
    basis = _input_basis(raw)
    if attempt != issued.attempt_id or not _matches(
        basis, _source_pins(canonical)
    ):
        raise StartupReadError("Unmatched startup Model attempt")
    if status == "pending" and model is None and artifact is None:
        return None
    if (
        status != "committed"
        or not isinstance(model, str)
        or not model.strip()
        or not isinstance(artifact, str)
        or not artifact.strip()
        or model != installed
        or artifact != issued.checked_artifact
        or (
            (model == canonical.model_sha256)
            != (artifact == canonical.artifact_sha256)
        )
    ):
        raise StartupReadError("Unmatched committed Model outcome")
    return replace(canonical, model_sha256=model, artifact_sha256=artifact)


def _matches(basis: dict[str, object], pins: dict[str, str]) -> bool:
    return all(basis.get(key) == value for key, value in pins.items())


def _decode_structure(
    final: FinalStartupProjection, issued: str, data: object
) -> ObservedStructure | None:
    row = _row(
        data,
        [
            "instance_id",
            "attempt_id",
            "status",
            "input_basis",
            "structure_basis",
            "model_basis",
            "identity_basis",
        ],
    )
    if row is None:
        return None
    instance, attempt, status, raw, structure, model, identity = row
    _settlement(status, "Structure")
    if (instance, attempt, status) != (
        final.canonical.instance_id,
        issued,
        "committed",
    ):
        raise StartupReadError("Expected one complete Structure outcome")
    basis = _input_basis(raw)
    pins = {
        **_source_pins(final.canonical),
        "model": final.effective.model_sha256,
        "artifact": final.effective.artifact_sha256,
        "publication": final.publication,
    }
    if not _matches(basis, pins):
        raise StartupReadError("Unmatched Structure input projection")
    if (
        model != final.effective.model_sha256
        or not isinstance(identity, str)
        or not identity.strip()
        or basis.get("identity_basis") != identity
        or not isinstance(structure, str)
        or not structure.strip()
    ):
        raise StartupReadError("Unmatched Structure publication")
    return ObservedStructure(issued, identity, structure)


def _require_pin(value: str, label: str) -> None:
    if not value.strip():
        raise StartupReadError(f"Expected {label}")


type _Read = Callable[[str, str, list[str]], object]


def _read_model(
    read: _Read,
    canonical: ForegroundSelection,
    selected: CheckEmptyConfig | IssuedModelAttempt,
) -> ForegroundSelection | None:
    if isinstance(selected, CheckEmptyConfig):
        _require_pin(
            selected.canonical_layout,
            "the checked Canonical projection layout",
        )
        _decode_empty_config(
            read(
                "config",
                READ_STARTUP_CONFIG,
                [
                    *canonical.committed_row()[1:],
                    canonical.model_sha256,
                    selected.canonical_layout,
                ],
            )
        )
        return canonical
    _require_pin(selected.attempt_id, "the issued Model build attempt")
    data = read(
        "model",
        READ_MODEL_OUTCOME,
        [canonical.instance_id, selected.attempt_id],
    )
    return _decode_model(canonical, selected, data)


def _read_final_projection(
    read: _Read,
    observed: ObservedForeground,
    effective: ForegroundSelection,
    job: str | None,
) -> FinalStartupProjection | None:
    source = observed.selection
    if effective == source:
        if job is not None:
            raise StartupReadError(
                "Unexpected reprojection for unchanged Model"
            )
        return FinalStartupProjection(source, source, observed.transaction_id)
    if job is None:
        return None
    _require_pin(job, "the issued startup projection job")
    row = _row(
        read("reprojection", READ_REPROJECTION, [job]),
        [
            "projection_job",
            "foreground_attempt_id",
            "model_sha256",
            "artifact_sha256",
        ],
    )
    if row is None:
        return None
    if row != [
        job,
        source.attempt_id,
        effective.model_sha256,
        effective.artifact_sha256,
    ]:
        raise StartupReadError("Unmatched startup reprojection")
    return FinalStartupProjection(source, effective, f"{job}/atoms")


def read_startup_outcomes(
    reader: StartupReader,
    invocation: str,
    canonical: ForegroundSelection,
    pins: StartupReadPins,
    *,
    check_active: Callable[[], None] | None = None,
) -> StartupOutcomeObservation | None:
    """Read one tick in dependency order. Missing evidence is never a refusal or Ready."""

    def read(step: str, sql: str, arguments: list[str]) -> object:
        if check_active is not None:
            check_active()
        return read_startup_rows(
            reader, f"{invocation}/{step}", canonical, sql, arguments
        )

    marker = read("marker", READ_FOREGROUND, [canonical.attempt_id])
    if not decode_foreground(marker, canonical) or pins.model is None:
        return None
    model = _read_model(read, canonical, pins.model)
    if model is None:
        return None
    final = _read_final_projection(
        read, ObservedForeground(canonical), model, pins.reprojection_job
    )
    if final is None:
        return None
    structure = None
    if pins.structure_attempt is not None:
        _require_pin(pins.structure_attempt, "the issued Structure attempt")
        structure = _decode_structure(
            final,
            pins.structure_attempt,
            read(
                "structure",
                READ_STRUCTURE_OUTCOME,
                [canonical.instance_id, pins.structure_attempt],
            ),
        )
    return StartupOutcomeObservation(final, structure)
