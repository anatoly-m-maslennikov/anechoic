"""EP11 read order, exact correlation, and pending/terminal distinctions."""

import json
from unittest.mock import Mock

import pytest

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    Connection,
)
from .._startup_marker import READ_FOREGROUND, ForegroundSelection
from .._startup_outcomes import (
    READ_MODEL_OUTCOME,
    READ_REPROJECTION,
    READ_STARTUP_CONFIG,
    READ_STRUCTURE_OUTCOME,
    CheckEmptyConfig,
    IssuedModelAttempt,
    StartupReadError,
    StartupReadPins,
    read_startup_outcomes,
)

SOURCE = ForegroundSelection(
    "project",
    "runtime",
    "instance",
    "database",
    "storage",
    "server",
    "startup",
    "foreground",
    "stage-generation",
    "canonical-model",
    "canonical-artifact",
)
SOURCE_PINS = {
    "foreground_attempt": SOURCE.attempt_id,
    "generation": SOURCE.generation,
    "canonical_model": SOURCE.model_sha256,
    "canonical_artifact": SOURCE.artifact_sha256,
}
CHANGED = StartupReadPins(
    IssuedModelAttempt("model", "new-artifact"), "job", "structure"
)
_CONFIG_COLUMNS = ["roster", "templates"]
_MODEL_COLUMNS = [
    "attempt_id",
    "status",
    "input_basis",
    "model",
    "artifact",
    "installed_model",
]
_REPROJECTION_COLUMNS = [
    "projection_job",
    "foreground_attempt_id",
    "model_sha256",
    "artifact_sha256",
]
_STRUCTURE_COLUMNS = [
    "instance_id",
    "attempt_id",
    "status",
    "input_basis",
    "structure_basis",
    "model_basis",
    "identity_basis",
]


def reply(columns, *rows):
    return {"data": {"column_names": columns, "rows": list(rows)}}


def marker(*rows):
    columns = (
        READ_FOREGROUND.partition(" FROM ")[0]
        .removeprefix("SELECT ")
        .split(", ")
    )
    return reply(columns, *rows)


def model_outcome(
    *,
    model: str | None = "new-model",
    artifact: str | None = "new-artifact",
    status="committed",
    installed: str | None = "new-model",
    **overrides,
):
    return reply(
        _MODEL_COLUMNS,
        [
            "model",
            status,
            json.dumps(SOURCE_PINS | overrides),
            model,
            artifact,
            installed,
        ],
    )


def structure_outcome(
    publication="job/atoms",
    model="new-model",
    artifact="new-artifact",
    **overrides,
):
    basis = SOURCE_PINS | {
        "model": model,
        "artifact": artifact,
        "publication": publication,
        "identity_basis": "identity",
    }
    return reply(
        _STRUCTURE_COLUMNS,
        [
            "instance",
            "structure",
            "committed",
            json.dumps(basis | overrides),
            "structure-basis",
            model,
            "identity",
        ],
    )


@pytest.fixture
def port():
    scope = {
        "project": SOURCE.project,
        "runtime": SOURCE.runtime,
        "instance_id": SOURCE.instance_id,
        "database": SOURCE.database,
        "storage_id": SOURCE.storage_id,
        "original_component": "C201",
    }
    adapter = Mock(_server_instance=SOURCE.server_instance)
    return (
        adapter,
        Connection(
            **scope,
            invocation_id="open",
            connection_id="issued-ro",
            mode="RO",
            _owner=adapter,
        ),
        AdmissionContext(
            **scope,
            target="project-db",
            operation="read_sql",
            authority_ref="read",
        ),
    )


def observe(port, pins, *results, check_active=None):
    port[0].read_sql.side_effect = results
    return read_startup_outcomes(
        port, "tick", SOURCE, pins, check_active=check_active
    )


def assert_reads(port, *queries):
    calls = port[0].read_sql.call_args_list
    assert [(call.args[2], call.args[3]) for call in calls] == list(queries)
    assert len({call.args[1] for call in calls}) == len(calls)
    for call in calls:
        assert call.args[0] is port[1] and call.kwargs["context"] is port[2]


@pytest.mark.parametrize(
    "marker_reply",
    [
        marker(),
        marker(["done", SOURCE.attempt_id, SOURCE.generation] + [None] * 10),
    ],
)
def test_no_marker_never_reads_owner_outcomes(port, marker_reply):
    assert observe(port, CHANGED, marker_reply) is None
    assert_reads(port, (READ_FOREGROUND, [SOURCE.attempt_id]))


def test_checked_empty_retains_canonical_and_reads_structure(port):
    result = observe(
        port,
        StartupReadPins(
            CheckEmptyConfig("layout"), structure_attempt="structure"
        ),
        marker(SOURCE.committed_row()),
        reply(_CONFIG_COLUMNS, ["[]", "templates"]),
        structure_outcome(
            "foreground/stage", SOURCE.model_sha256, SOURCE.artifact_sha256
        ),
    )
    assert result is not None and result.structure is not None
    assert result.projection.canonical == result.projection.effective == SOURCE
    assert result.projection.publication == "foreground/stage"
    assert result.structure.structure_basis == "structure-basis"
    assert_reads(
        port,
        (READ_FOREGROUND, [SOURCE.attempt_id]),
        (
            READ_STARTUP_CONFIG,
            [*SOURCE.committed_row()[1:], SOURCE.model_sha256, "layout"],
        ),
        (READ_STRUCTURE_OUTCOME, ["instance", "structure"]),
    )


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (["[{}]", "templates"],),
        (["{}", "templates"],),
        (["[]", " "],),
        (["[", "templates"],),
        (["[]", "templates"], ["[]", "templates"]),
    ],
)
def test_nonempty_missing_or_bad_config_is_not_no_build(port, rows):
    with pytest.raises(StartupReadError):
        observe(
            port,
            StartupReadPins(CheckEmptyConfig("layout")),
            marker(SOURCE.committed_row()),
            reply(_CONFIG_COLUMNS, *rows),
        )
    assert port[0].read_sql.call_count == 2


@pytest.mark.parametrize(
    "data",
    [
        reply(_MODEL_COLUMNS),
        model_outcome(
            status="pending", model=None, artifact=None, installed=None
        ),
    ],
)
def test_missing_or_correlated_pending_model_never_reads_reprojection(
    port, data
):
    assert observe(port, CHANGED, marker(SOURCE.committed_row()), data) is None
    assert_reads(
        port,
        (READ_FOREGROUND, [SOURCE.attempt_id]),
        (READ_MODEL_OUTCOME, ["instance", "model"]),
    )


@pytest.mark.parametrize(
    "result, message",
    [
        (
            model_outcome(
                status="pending", model=None, artifact=None, generation="wrong"
            ),
            "Unmatched startup Model attempt",
        ),
        (model_outcome(status="failed"), "Startup Model build failed"),
        (model_outcome(status="unknown"), "Startup Model settlement unknown"),
        (model_outcome(installed=None), "Unmatched committed Model outcome"),
        (
            model_outcome(artifact="unverified"),
            "Unmatched committed Model outcome",
        ),
        (
            model_outcome(
                model=SOURCE.model_sha256, installed=SOURCE.model_sha256
            ),
            "Unmatched committed Model outcome",
        ),
    ],
)
def test_terminal_model_outcome_stops_the_tick(port, result, message):
    with pytest.raises(StartupReadError, match=message):
        observe(port, CHANGED, marker(SOURCE.committed_row()), result)
    assert port[0].read_sql.call_count == 2


def test_committed_unchanged_model_does_not_read_reprojection(port):
    unchanged = model_outcome(
        model=SOURCE.model_sha256,
        artifact=SOURCE.artifact_sha256,
        installed=SOURCE.model_sha256,
    )
    issued = IssuedModelAttempt("model", SOURCE.artifact_sha256)
    observation = observe(
        port,
        StartupReadPins(issued),
        marker(SOURCE.committed_row()),
        unchanged,
    )
    assert observation is not None and observation.structure is None
    assert observation.projection.effective == SOURCE
    assert observation.projection.publication == "foreground/stage"
    assert port[0].read_sql.call_count == 2


@pytest.mark.parametrize("pin", [None, "job"])
def test_changed_model_with_missing_job_or_row_stays_pending(port, pin):
    assert (
        observe(
            port,
            StartupReadPins(CHANGED.model, pin, "structure"),
            marker(SOURCE.committed_row()),
            model_outcome(),
            reply(_REPROJECTION_COLUMNS),
        )
        is None
    )
    assert port[0].read_sql.call_count == (2 if pin is None else 3)


@pytest.mark.parametrize(
    "bad",
    [
        ["another-job", "foreground", "new-model", "new-artifact"],
        ["job", "another-attempt", "new-model", "new-artifact"],
        ["job", "foreground", "canonical-model", "new-artifact"],
        ["job", "foreground", "new-model", "canonical-artifact"],
    ],
)
def test_mismatched_reprojection_is_not_filtered_into_pending(port, bad):
    with pytest.raises(
        StartupReadError, match="Unmatched startup reprojection"
    ):
        observe(
            port,
            CHANGED,
            marker(SOURCE.committed_row()),
            model_outcome(),
            reply(_REPROJECTION_COLUMNS, bad),
        )
    assert port[0].read_sql.call_count == 3


@pytest.mark.parametrize("structure", [False, True])
def test_changed_model_requires_distinct_exact_refresh_before_structure(
    port, structure
):
    outcome = observe(
        port,
        CHANGED,
        marker(SOURCE.committed_row()),
        model_outcome(),
        reply(
            _REPROJECTION_COLUMNS,
            ["job", SOURCE.attempt_id, "new-model", "new-artifact"],
        ),
        structure_outcome() if structure else reply(_STRUCTURE_COLUMNS),
    )
    assert outcome is not None
    assert (outcome.structure is not None) == structure
    assert outcome.projection.publication == "job/atoms"
    assert outcome.projection.effective.generation == SOURCE.generation
    assert outcome.projection.effective.attempt_id == SOURCE.attempt_id
    assert outcome.projection.effective.artifact_sha256 == "new-artifact"
    assert_reads(
        port,
        (READ_FOREGROUND, [SOURCE.attempt_id]),
        (READ_MODEL_OUTCOME, ["instance", "model"]),
        (READ_REPROJECTION, ["job"]),
        (READ_STRUCTURE_OUTCOME, ["instance", "structure"]),
    )


@pytest.mark.parametrize(
    "structure, error",
    [
        (
            structure_outcome(generation="wrong"),
            "Unmatched Structure input projection",
        ),
        (
            structure_outcome(publication="foreground/stage"),
            "Unmatched Structure input projection",
        ),
        (
            structure_outcome(identity_basis="wrong"),
            "Unmatched Structure publication",
        ),
        (
            reply(
                _STRUCTURE_COLUMNS,
                ["instance", "structure", "pending", "{}", None, None, None],
            ),
            "Expected one complete Structure outcome",
        ),
        (
            reply(
                _STRUCTURE_COLUMNS,
                ["instance", "structure", "failed", "{}", None, None, None],
            ),
            "Startup Structure build failed",
        ),
        (
            reply(
                _STRUCTURE_COLUMNS,
                ["instance", "structure", "unknown", "{}", None, None, None],
            ),
            "Startup Structure settlement unknown",
        ),
    ],
)
def test_structure_checks_exact_input_and_current_singleton(
    port, structure, error
):
    with pytest.raises(StartupReadError, match=error):
        observe(
            port,
            CHANGED,
            marker(SOURCE.committed_row()),
            model_outcome(),
            reply(
                _REPROJECTION_COLUMNS,
                ["job", SOURCE.attempt_id, "new-model", "new-artifact"],
            ),
            structure,
        )
    assert port[0].read_sql.call_count == 4


def test_shutdown_or_terminal_ep38_guard_is_checked_between_reads(port):
    terminal = RuntimeError("startup terminated")
    guard = Mock(side_effect=[None, terminal])
    with pytest.raises(RuntimeError, match="startup terminated"):
        observe(
            port,
            CHANGED,
            marker(SOURCE.committed_row()),
            model_outcome(),
            check_active=guard,
        )
    assert_reads(port, (READ_FOREGROUND, [SOURCE.attempt_id]))
