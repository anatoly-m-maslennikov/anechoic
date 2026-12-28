"""Check the EP11 foreground result boundary without granting Ready."""

from dataclasses import replace

import pytest

from .._startup_marker import (
    READ_FOREGROUND,
    ForegroundSelection,
    decode_foreground,
)

_EXPECTED = ForegroundSelection(
    "project",
    "runtime",
    "instance",
    "database",
    "storage",
    "server",
    "startup",
    "attempt",
    "generation",
    "model",
    "artifact",
)


def _data(*rows):
    columns = (
        READ_FOREGROUND.partition(" FROM ")[0]
        .removeprefix("SELECT ")
        .split(", ")
    )
    return {"column_names": columns, "rows": list(rows)}


@pytest.mark.parametrize(
    "status,generation",
    [("started", None), ("failed", None), ("done", "generation")],
)
def test_ordinary_attempt_is_not_startup_evidence(status, generation):
    assert not decode_foreground(
        _data([status, _EXPECTED.attempt_id, generation] + [None] * 10),
        _EXPECTED,
    )


def test_foreground_requires_the_exact_committed_marker():
    assert not decode_foreground(_data(), _EXPECTED)
    assert decode_foreground(_data(_EXPECTED.committed_row()), _EXPECTED)
    with pytest.raises(ValueError, match="unmatched"):
        decode_foreground(
            _data(replace(_EXPECTED, generation="other").committed_row()),
            _EXPECTED,
        )


def test_malformed_read_is_terminal():
    row = _EXPECTED.committed_row()
    with pytest.raises(ValueError, match="Incomplete"):
        decode_foreground(_data([*row[:-1], None]), _EXPECTED)
    with pytest.raises(ValueError, match="at most one"):
        decode_foreground(_data(row, row), _EXPECTED)
    data = _data(row)
    data["column_names"].reverse()
    with pytest.raises(ValueError, match="result columns"):
        decode_foreground(data, _EXPECTED)


@pytest.mark.parametrize("row", [None, [], ["started", "attempt", None]])
def test_malformed_row_is_not_pending(row):
    with pytest.raises(ValueError, match="Incomplete startup marker row"):
        decode_foreground(_data(row), _EXPECTED)


@pytest.mark.parametrize("rows", [None, "", {}])
def test_malformed_row_collection_is_not_pending(rows):
    data = _data()
    data["rows"] = rows
    with pytest.raises(ValueError, match="at most one load attempt row"):
        decode_foreground(data, _EXPECTED)
