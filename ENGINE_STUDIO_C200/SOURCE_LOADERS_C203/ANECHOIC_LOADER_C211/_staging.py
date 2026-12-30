"""C211 SQL lowering; keep in order with the checked AnechoicStageSql plan."""

import json

from ._checkpoint_sql import statements as checkpoint_statements
from ._types import IngestionIssue, RetainedCarrier, StagedAtom

START_ATTEMPT = (
    "INSERT INTO anechoic_loader.stg_ops_load_attempts "
    "(attempt_id, status) VALUES (?, 'started');"
)
FAIL_ATTEMPT = (
    "WITH failed AS (UPDATE anechoic_loader.stg_ops_load_attempts SET status = 'failed' "
    "WHERE attempt_id = ? AND status = 'started' RETURNING attempt_id) "
    "SELECT CASE WHEN count(*) = 1 THEN true ELSE error('Invalid failed load attempt') END FROM failed;"
)


def _captures_and_issues(attempt, changes):
    captures = {}
    issues = []
    for change, carrier in (
        (entry.change, entry.carrier) for entry in changes
    ):
        if change.kind == "renamed":
            captures[change.path] = {
                "filepath": change.path,
                "filename": None,
                "header": None,
                "content": None,
            }
        captures[carrier.filepath] = {
            "filepath": carrier.filepath,
            "filename": carrier.filename
            if isinstance(carrier, StagedAtom)
            else None,
            "header": carrier.header
            if isinstance(carrier, StagedAtom)
            else None,
            "content": carrier.content
            if isinstance(carrier, StagedAtom)
            else None,
        }
        if isinstance(carrier, RetainedCarrier):
            captures[carrier.filepath]["reuse_staged"] = carrier.staged
        if isinstance(carrier, IngestionIssue):
            issues.append(
                (
                    "INSERT INTO anechoic_loader.stg_ops_ingestion_issues_atoms "
                    "(attempt_id, filename, filepath, code, message) VALUES (?, ?, ?, ?, ?);",
                    [
                        attempt,
                        carrier.filename,
                        carrier.filepath,
                        carrier.code,
                        carrier.message,
                    ],
                )
            )
    return list(captures.values()), issues


def stage_transaction(
    request, changes, *, checkpoint=None, raw_markdown=False
):
    attempt = request.attempt_id
    previous = request.previous_generation
    foreground = request.phase == "foreground"
    unpinned_foreground = foreground and not raw_markdown
    captures, issues = _captures_and_issues(attempt, changes)
    if any("reuse_staged" in entry for entry in captures) and (
        not raw_markdown or checkpoint is None or not request.full_inventory
    ):
        raise ValueError(
            "Retained carriers require a bound raw snapshot checkpoint"
        )
    if raw_markdown:
        captures = [{"reuse_staged": None, **entry} for entry in captures]
    return [
        *([_RAW_LAYOUT_GUARD] if raw_markdown else []),
        (
            "WITH staged AS (UPDATE anechoic_loader.stg_ops_load_attempts SET status = 'done', "
            "generation = ?, generation_no = (SELECT COALESCE(max(generation_no), 0) + 1 "
            "FROM anechoic_loader.stg_ops_load_attempts), retained = true "
            "WHERE attempt_id = ? AND status = 'started' AND "
            "((?::BOOLEAN AND ?::VARCHAR IS NULL) OR (NOT ?::BOOLEAN AND ?::VARCHAR IS NOT DISTINCT FROM "
            "(SELECT generation FROM anechoic_loader.stg_ops_load_attempts "
            "WHERE status = 'done' ORDER BY generation_no DESC LIMIT 1))) RETURNING generation_no) "
            "SELECT CASE WHEN count(*) = 1 THEN true ELSE error('Invalid staged generation or predecessor') END FROM staged;",
            [
                request.generation,
                attempt,
                unpinned_foreground,
                previous,
                unpinned_foreground,
                previous,
            ],
        ),
        *_version_statements(
            captures,
            request.full_inventory,
            attempt=attempt,
            raw_markdown=raw_markdown,
        ),
        *issues,
        *(
            checkpoint_statements(request, checkpoint, atomic=False)
            if checkpoint is not None
            else []
        ),
    ]


_GENERATION_PIN = "(SELECT number FROM temp.main.c211_attempt_generation)"
_RAW_LAYOUT_GUARD = (
    "SELECT CASE WHEN typeof((SELECT first(content) FROM anechoic_loader.stg_atoms)) = 'VARCHAR' "
    "THEN true ELSE error('Raw staging requires explicit STG schema transition') END;",
    [],
)
_RAW_CAPTURE = (
    "CREATE TEMP TABLE c211_capture AS SELECT filepath, filename, "
    "coalesce(header, 'null'::JSON) AS header, content, reuse_staged FROM "
    "(SELECT unnest(carrier) FROM (SELECT unnest(json_transform_strict(?::JSON, "
    '\'[{"filepath":"VARCHAR","filename":"VARCHAR","header":"JSON","content":"VARCHAR","reuse_staged":"BOOLEAN"}]\')) AS carrier));'
)


_REUSED_ROWS_GUARD = (
    "SELECT CASE WHEN EXISTS (SELECT 1 FROM temp.main.c211_capture c WHERE c.reuse_staged IS NOT NULL "
    "AND (SELECT count(*) FROM anechoic_loader.stg_atoms s WHERE s.filepath=c.filepath "
    "AND s.valid_until IS NULL) <> CASE WHEN c.reuse_staged THEN 1 ELSE 0 END) "
    "THEN error('Retained checkpoint carrier disagrees with STG') ELSE true END;",
    [],
)


def _version_statements(
    captures, full_inventory, *, attempt, raw_markdown=False
):
    if attempt is None:
        serial, pin_params = _GENERATION_PIN, []
    else:
        serial = "(SELECT generation_no FROM anechoic_loader.stg_ops_load_attempts WHERE attempt_id = ?)"
        pin_params = [attempt]
    replaceable = " AND captured.reuse_staged IS NULL " if raw_markdown else ""
    return [
        (
            _RAW_CAPTURE
            if raw_markdown
            else (
                "CREATE TEMP TABLE c211_capture AS SELECT filepath, filename, "
                "coalesce(header, 'null'::JSON) AS header, coalesce(content, 'null'::JSON) AS content FROM "
                "(SELECT unnest(carrier) FROM (SELECT unnest(json_transform_strict(?::JSON, "
                '\'[{"filepath":"VARCHAR","filename":"VARCHAR","header":"JSON","content":"JSON"}]\')) AS carrier));'
            ),
            [
                json.dumps(
                    captures,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                )
            ],
        ),
        *([_REUSED_ROWS_GUARD] if raw_markdown else []),
        (
            "UPDATE anechoic_loader.stg_atoms AS old SET valid_until = "  # noqa: S608 - fixed generation expression; values bound
            + serial
            + " WHERE old.valid_until IS NULL AND (EXISTS "
            "(SELECT 1 FROM temp.main.c211_capture AS captured WHERE captured.filepath = old.filepath "
            + replaceable
            + "AND (captured.filename IS DISTINCT FROM old.filename OR captured.header IS DISTINCT FROM old.header "
            "OR captured.content IS DISTINCT FROM old.content)) OR "
            "(?::BOOLEAN AND NOT EXISTS (SELECT 1 FROM temp.main.c211_capture AS captured WHERE captured.filepath = old.filepath)));",
            [*pin_params, full_inventory],
        ),
        (
            "INSERT INTO anechoic_loader.stg_atoms (filepath, valid_from, filename, header, content) "  # noqa: S608 - fixed generation expression; values bound
            "SELECT captured.filepath, "
            + serial
            + ", captured.filename, captured.header, captured.content "
            "FROM temp.main.c211_capture AS captured WHERE captured.filename IS NOT NULL AND NOT EXISTS ("
            "SELECT 1 FROM anechoic_loader.stg_atoms AS prior WHERE prior.filepath = captured.filepath AND prior.valid_until IS NULL);",
            pin_params.copy(),
        ),
        ("DROP TABLE temp.main.c211_capture;", []),
    ]


def _guarded_finish(basis, startup_id, result):
    """Lower DraftC211ForegroundCompletion.guardedFinish in its result slot."""
    sql, parameters = result
    return (
        f"WITH observed AS MATERIALIZED ({sql}), coverage AS ("  # noqa: S608 - admitted C217 SQL; all values bound
        "SELECT CASE WHEN count(*) = 1 AND coalesce(bool_and(attempt = ? AND generation = ? AND "
        "model = ? AND artifact = ? AND coverage_ok IS TRUE), false) "
        "THEN true ELSE error('Expected one exact covered foreground result') END AS exact FROM observed"
        "), completed AS (UPDATE anechoic_loader.stg_ops_load_attempts SET status = 'done', generation = ?, "
        f"generation_no = {_GENERATION_PIN}, retained = true, "
        "startup_id = ?, project_id = ?, runtime_id = ?, instance_id = ?, database_id = ?, storage_id = ?, "
        "server_instance = ?, model_sha256 = ?, artifact_sha256 = ?, stage_transaction_id = attempt_id || '/stage' "
        "FROM coverage WHERE exact AND attempt_id = ? AND status = 'started' "
        "RETURNING attempt_id AS attempt, generation, model_sha256 AS model, artifact_sha256 AS artifact) "
        "SELECT first(attempt) AS attempt, first(generation) AS generation, first(model) AS model, "
        "first(artifact) AS artifact, CASE WHEN count(*) = 1 THEN true "
        "ELSE error('Expected one foreground completion') END AS coverage_ok FROM completed;",
        [
            *parameters,
            basis.attempt,
            basis.generation,
            basis.model,
            basis.artifact,
            basis.generation,
            startup_id,
            basis.scope.project,
            basis.scope.runtime,
            basis.scope.instance_id,
            basis.database,
            basis.storage_id,
            basis.server_instance,
            basis.model,
            basis.artifact,
            basis.attempt,
        ],
    )


def atomic_stage_transaction(
    request, changes, checked_projection, *, basis, startup_id, checkpoint=None
):
    """Compose the bound C217 program after staging, before the final transition."""
    if not checked_projection:
        raise ValueError("Expected the issued C217 projection statements")
    attempt = request.attempt_id
    previous = request.previous_generation
    foreground = request.phase == "foreground"
    captures, issues = _captures_and_issues(attempt, changes)
    statements = [
        (
            "CREATE TEMP TABLE c211_attempt_generation AS "
            "SELECT CASE WHEN EXISTS (SELECT 1 FROM anechoic_loader.stg_ops_load_attempts "
            "WHERE attempt_id=? AND status='started') AND ((?::BOOLEAN AND ?::VARCHAR IS NULL) OR "
            "(NOT ?::BOOLEAN AND ?::VARCHAR = (SELECT generation FROM anechoic_loader.stg_ops_load_attempts "
            "WHERE status='done' ORDER BY generation_no DESC LIMIT 1))) "
            "THEN (SELECT coalesce(max(generation_no),0)+1 FROM anechoic_loader.stg_ops_load_attempts) "
            "ELSE error('Invalid staged generation or predecessor') END AS number;",
            [attempt, foreground, previous, foreground, previous],
        ),
        *_version_statements(captures, request.full_inventory, attempt=None),
        *issues,
        *(
            checkpoint_statements(request, checkpoint, atomic=True)
            if checkpoint is not None
            else []
        ),
        *checked_projection,
    ]
    projection_result_index = len(statements) - 1
    if foreground:
        statements[projection_result_index] = _guarded_finish(
            basis, startup_id, statements[projection_result_index]
        )
    else:
        statements.append(
            (
                "WITH completed AS (UPDATE anechoic_loader.stg_ops_load_attempts SET status='done',generation=?,"
                "generation_no=(SELECT number FROM temp.main.c211_attempt_generation),retained=true "
                "WHERE status='started' AND attempt_id=? RETURNING attempt_id) "
                "SELECT CASE WHEN count(*)=1 THEN true ELSE error('Invalid staged attempt completion') END FROM completed;",
                [request.generation, attempt],
            )
        )
    statements.append(("DROP TABLE temp.main.c211_attempt_generation;", []))
    return statements, projection_result_index
