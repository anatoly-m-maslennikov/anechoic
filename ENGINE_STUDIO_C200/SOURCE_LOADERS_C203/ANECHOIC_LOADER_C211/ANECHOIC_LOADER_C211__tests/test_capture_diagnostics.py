"""Coverage for path-local intake and its public diagnostics."""

import json

import pytest

from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._capture import (
    capture_carriers,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    Change,
    IngestionIssue,
    LoadRequest,
    Removed,
    Scope,
    StagedAtom,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    _capture_exact,
)


def test_a_vanished_file_does_not_drop_its_peer_or_log_carrier_bytes(capsys):
    scope = Scope("p", "runtime", "instance")
    request = LoadRequest(
        "attempt",
        scope,
        "watcher",
        "new",
        "prior",
        "continuous",
        ("/p",),
        (
            Change("changed", "/p/raced.md"),
            Change("changed", "/p/good.md"),
            Change("removed", "/p/removed.md"),
        ),
    )

    def read(path):
        if path == "/p/raced.md":
            raise FileNotFoundError("raw exception detail")
        assert path == "/p/good.md"
        return b"---\nid: sample\n---\n## Summary\nnot logged\n"

    observed = _capture_exact(
        None, request, lambda value: capture_carriers(value, read)
    )
    raced, good, removed = (entry.carrier for entry in observed.changes)
    assert isinstance(raced, IngestionIssue)
    assert raced.code == "CARRIER_VANISHED"
    assert isinstance(good, StagedAtom)
    assert isinstance(removed, Removed)
    streams = capsys.readouterr()
    assert streams.out == ""
    assert "raw exception detail" not in streams.err
    assert "not logged" not in streams.err
    assert json.loads(streams.err) == {
        "component": "C211",
        "event": "path_issue",
        "project": "p",
        "runtime": "runtime",
        "instance": "instance",
        "watcher": "watcher",
        "attempt": "attempt",
        "phase": "continuous",
        "predecessor": "prior",
        "path": "/p/raced.md",
        "code": "CARRIER_VANISHED",
        "disposition": "observed",
    }


def test_unclassified_capture_failure_is_not_an_authorized_retirement():
    request = LoadRequest(
        "attempt",
        Scope("p", "runtime", "instance"),
        "watcher",
        "new",
        "prior",
        "continuous",
        ("/p",),
        (Change("changed", "/p/raced.md"),),
    )

    def unstable(_path):
        raise OSError("changed during read")

    with pytest.raises(OSError, match="changed during read"):
        capture_carriers(request, unstable)
