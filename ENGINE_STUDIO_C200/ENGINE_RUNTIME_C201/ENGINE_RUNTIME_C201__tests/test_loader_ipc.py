"""Disposable local Unix-socket controls for C201's loader transport."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201 import _loader_replies
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._loader_ipc import (
    LoaderExchangeUnknown,
    exchange,
)
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._loader_launch import LoaderChild
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._resident_staging import (
    ResidentStaging,
)


def _serve(listener, response):
    """Verify each connection carries exactly one loader request."""
    connection, _ = listener.accept()
    with connection:
        connection.settimeout(3)
        with connection.makefile("rb") as source:
            line = source.readline()
            assert line.endswith(b"\n")
            connection.sendall(response)
            connection.shutdown(socket.SHUT_WR)
            assert source.read(1) == b""
            return json.loads(line)


@pytest.mark.parametrize(
    ("response", "expected", "error"),
    (
        (
            b'{"registration":null,"staging":{"result":"refused"}}\n',
            {"registration": None, "staging": {"result": "refused"}},
            None,
        ),
        (b'{"registration":null}', None, "complete reply record"),
        (b"{broken}\n", None, "invalid JSON"),
        (b'{"registration":{},"registration":null}\n', None, "invalid JSON"),
    ),
)
def test_one_terminal_loader_exchange(response, expected, error):
    request = {"method": "start_loaders", "folder": "/selected/.anechoic"}
    with (
        TemporaryDirectory(dir="/tmp") as scratch,
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener,
        ThreadPoolExecutor(max_workers=1) as server,
    ):
        address = Path(scratch) / "loader.sock"
        listener.bind(str(address))
        listener.listen(2)
        listener.settimeout(3)
        result = server.submit(_serve, listener, response)
        if error is None:
            assert exchange(address, request) == expected
        else:
            with pytest.raises(LoaderExchangeUnknown, match=error):
                exchange(address, request)
        assert result.result(timeout=3) == request
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()


def test_connect_refusal_proves_no_registration_and_needs_no_removal(
    tmp_path, monkeypatch
):
    child = Mock(spec=LoaderChild, address=tmp_path / "missing.sock")
    staging = ResidentStaging(
        child, {"anechoic_folder": "/selected/.anechoic"}, "issued"
    )
    started = staging.start("start-1", "g1")
    assert (
        started.registration_settlement == "not_started"
        and started.registration is None
    )
    assert (
        started.error is not None
        and started.error["code"] == "start_not_dispatched"
    )
    monkeypatch.setattr(
        _loader_replies,
        "stop_loaders",
        lambda *_: pytest.fail("Unexpected EP39"),
    )
    assert staging.stop("stop-1") is None


@pytest.mark.parametrize("matched", (True, False))
def test_failed_first_stage_retains_only_exact_registration_and_effect(
    monkeypatch, matched
):
    binding = {"anechoic_folder": "/project/.anechoic", "manifest": "admitted"}
    expected = {"project": binding, "attempt_id": "start-1"}
    observed = expected if matched else {**expected, "attempt_id": "start-0"}
    marker = {
        "connection_id": "issued",
        "transaction_id": "start-1/start",
        "commit_id": "confirmed",
    }
    failure = {
        "code": "read_source",
        "trace": "trace-1",
        "additional_errors": [],
    }
    calls = []

    def exchange_once(_address, request):
        calls.append(request)
        return {
            "registration": observed,
            "staging": {
                "error": failure,
                "warnings": [],
                "confirmed_effects": [marker],
            },
        }

    monkeypatch.setattr(_loader_replies, "exchange", exchange_once)
    outcome = _loader_replies.start_loaders(
        Path("/unused"), binding, "start-1", "g1", "issued"
    )
    assert outcome.registration == (expected if matched else None)
    assert outcome.registration_settlement == (
        "confirmed" if matched else "unknown"
    )
    assert outcome.error == (
        failure if matched else {"code": "start_outcome_unknown"}
    )
    assert outcome.stage is None
    assert outcome.confirmed_effects == ((marker,) if matched else ())
    assert len(calls) == 1


def test_stop_does_not_accept_registration_from_another_invocation(
    monkeypatch,
):
    binding = {"anechoic_folder": "/project/.anechoic"}
    monkeypatch.setattr(
        _loader_replies,
        "exchange",
        lambda _address, request: {
            "removal": {**request["context"], "invocation_id": "different"}
        },
    )
    stopped = _loader_replies.stop_loaders(
        Path("/unused"), binding, "start-1", "stop-1"
    )
    assert stopped.removal is None and stopped.error == {
        "code": "stop_outcome_unknown"
    }
