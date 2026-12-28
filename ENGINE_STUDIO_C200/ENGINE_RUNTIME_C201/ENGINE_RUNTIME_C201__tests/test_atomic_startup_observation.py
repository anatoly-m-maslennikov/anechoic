"""Exercise the C201 observation lane with one real JSON Lines exchange."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    Connection,
)
from .._atomic_resident import AtomicResidentProject, ForegroundStartupError
from .._loader_launch import LoaderChild
from .._resident_staging import ResidentStaging
from .._startup_marker import READ_FOREGROUND, ForegroundSelection
from .._startup_outcomes import (
    READ_STARTUP_CONFIG,
    CheckEmptyConfig,
    StartupReadPins,
)

_SCOPE = {
    "project": "project",
    "runtime": "runtime",
    "instance_id": "instance",
}
_BINDING = {
    "scope": _SCOPE,
    "anechoic_folder": "/project/.anechoic",
    "manifest": "manifest",
    "database": "database",
    "storage_id": "storage",
    "server_instance": "server",
    "watcher_id": "watcher",
    "anechoic_roots": ["/project/.anechoic"],
    "project_declaration": "/project/project.md",
}
_PROJECTION = {"model": "model", "artifact": "artifact"}
_SELECTION = ForegroundSelection(
    **_SCOPE,
    database="database",
    storage_id="storage",
    server_instance="server",
    startup_id="startup",
    attempt_id="start-instance",
    generation="generation-instance",
    model_sha256="model",
    artifact_sha256="artifact",
)
_REGISTRATION = {"project": _BINDING, "attempt_id": _SELECTION.attempt_id}
_START = {
    "method": "start_loaders",
    "folder": _BINDING["anechoic_folder"],
    "context": {
        **_REGISTRATION,
        "foreground_generation": _SELECTION.generation,
        "projection": _PROJECTION,
    },
}
_COLUMNS = (
    READ_FOREGROUND.partition(" FROM ")[0].removeprefix("SELECT ").split(", ")
)


def rows(*observed):
    return {"data": {"column_names": _COLUMNS, "rows": list(observed)}}


def commit(suffix):
    return {
        "connection_id": "writer",
        "transaction_id": f"{_SELECTION.attempt_id}/{suffix}",
        "commit_id": f"opaque-{suffix}",
    }


def success():
    return {
        "registration": _REGISTRATION,
        "staging": {
            "result": {
                "batch": {
                    "scope": _SCOPE,
                    "watcher_id": "watcher",
                    "generation": _SELECTION.generation,
                    "previous_generation": None,
                    "phase": "foreground",
                    "covered_paths": [
                        "/project/.anechoic",
                        "/project/project.md",
                    ],
                    "observed_effects": [],
                    "basis": None,
                    "covered_since": None,
                    "covered_through": None,
                },
                "committed": {"format_issues": []},
                "database_commit": commit("stage"),
                "projection": _PROJECTION,
            },
            "warnings": [],
            "confirmed_effects": [commit("start"), commit("stage")],
        },
    }


def refusal(code, effects=()):
    return {
        "registration": _REGISTRATION,
        "staging": {
            "error": {"code": code, "trace": None, "additional_errors": []},
            "warnings": [],
            "confirmed_effects": list(effects),
        },
    }


@contextmanager
def listener():
    with (
        TemporaryDirectory(prefix="c201-tick-", dir="/tmp") as scratch,
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server,
        ThreadPoolExecutor(max_workers=2) as threads,
    ):
        address = Path(scratch) / "loader.sock"
        server.bind(str(address))
        server.listen()
        server.settimeout(3)
        yield address, server, threads


@contextmanager
def receive(server, method):
    client, _ = server.accept()
    with client, client.makefile("rb") as source:
        client.settimeout(3)
        request = json.loads(source.readline())
        assert request["method"] == method
        yield client, source, request


def send(client, reply):
    client.sendall(json.dumps(reply).encode() + b"\n")


def remove(server):
    with receive(server, "stop_loaders") as (client, _, request):
        assert request["folder"] == _BINDING["anechoic_folder"]
        context = request["context"]
        assert context == {
            "project": _BINDING,
            "registered_by": _SELECTION.attempt_id,
            "invocation_id": context["invocation_id"],
        }
        assert context["invocation_id"].startswith("stop-")
        send(client, {"removal": context})


class _ProjectScope(BaseModel):
    project: str
    runtime: str
    instance_id: str


class _ProjectAdmission(BaseModel):
    scope: _ProjectScope
    server_instance: str


def project(address, *, shutdown=None):
    owner = Mock()
    owner.admission = _ProjectAdmission(
        scope=_ProjectScope(**_SCOPE), server_instance="server"
    )
    client = Mock(spec=LoaderChild, address=address)
    client.process.poll.return_value = None
    staging = ResidentStaging(client, _BINDING, "writer")
    read_scope = {
        **_SCOPE,
        "database": "database",
        "storage_id": "storage",
        "original_component": "C201",
    }
    adapter = Mock(_server_instance="server")
    reader = (
        adapter,
        Connection(
            **read_scope,
            invocation_id="fixture-open",
            connection_id="fixture-reader",
            mode="RO",
            _owner=adapter,
        ),
        AdmissionContext(
            **read_scope,
            target="/project/.anechoic_runtime/project.duckdb",
            operation="read_sql",
            authority_ref="fixture-read",
        ),
    )
    resident = AtomicResidentProject(
        owner,
        staging,
        _PROJECTION,
        startup_id="startup",
        startup_reader=reader,
        shutdown=shutdown,
    )
    return resident, adapter, owner


def assert_exact_reads(resident, adapter, count):
    _, handle, context = resident._startup_reader
    assert adapter.read_sql.call_count == count
    invocations = set()
    for read in adapter.read_sql.call_args_list:
        used, invocation, sql, pins = read.args
        assert used is handle and read.kwargs == {"context": context}
        assert sql == READ_FOREGROUND and pins == [_SELECTION.attempt_id]
        invocations.add(invocation)
    assert len(invocations) == count


def test_ep38_success_does_not_advance_an_ordinary_done_attempt():
    with listener() as (address, server, threads):
        resident, adapter, owner = project(address)
        adapter.read_sql.side_effect = [
            rows(),
            rows(
                ["done", _SELECTION.attempt_id, "generation-instance"]
                + [None] * 10
            ),
            rows(_SELECTION.committed_row()),
        ]

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START
                send(client, success())
            remove(server)

        served = threads.submit(wire)
        observed = resident.start()
        assert observed.selection == _SELECTION
        assert observed.transaction_id == "start-instance/stage"
        assert resident.readiness is None
        assert_exact_reads(resident, adapter, 3)
        owner.bind_atomic_tools.assert_not_called()
        with pytest.raises(RuntimeError, match="not Ready"):
            resident.bind_lifecycle()
        with pytest.raises(RuntimeError, match="single-use"):
            resident.start()
        resident.stop()
        resident.stop()
        served.result(timeout=3)
        owner.stop.assert_called_once()


@pytest.mark.parametrize("terminal", [None, "commit_outcome_unknown"])
def test_marker_advances_before_ep38_reply_and_late_failure_is_terminal(
    terminal,
):
    with listener() as (address, server, threads):
        resident, adapter, owner = project(address)
        adapter.read_sql.return_value = rows(_SELECTION.committed_row())
        release = Event()

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START and release.wait(3)
                send(
                    client,
                    success()
                    if terminal is None
                    else refusal(terminal, [commit("start")]),
                )
            remove(server)

        served = threads.submit(wire)
        started = threads.submit(resident.start)
        try:
            observed = started.result(timeout=2)
            assert observed.selection == _SELECTION
            assert resident.readiness is None
            owner.bind_atomic_tools.assert_not_called()
            assert_exact_reads(resident, adapter, 1)
        finally:
            release.set()
        assert resident._exchange is not None and resident._exchange.done.wait(
            2
        )
        if terminal:
            with pytest.raises(
                ForegroundStartupError, match=terminal
            ) as failed:
                resident.check_startup()
            assert failed.value.foreground == observed
            assert failed.value.confirmed_effects == (commit("start"),)
            assert resident.uncertain
        else:
            resident.check_startup()
        resident.stop()
        served.result(timeout=3)
        assert_exact_reads(resident, adapter, 1)


def test_pre_attempt_refusal_removes_only_confirmed_registration():
    with listener() as (address, server, threads):
        resident, adapter, owner = project(address)
        adapter.read_sql.return_value = rows()

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START
                send(client, refusal("read_source"))
            remove(server)

        served = threads.submit(wire)
        with pytest.raises(
            ForegroundStartupError, match="read_source"
        ) as failed:
            resident.start()
        assert failed.value.confirmed_effects == ()
        assert failed.value.foreground is None
        assert resident.readiness is None and not resident.uncertain
        resident.stop()
        served.result(timeout=3)
        owner.stop.assert_called_once()


def test_terminal_ep38_settlement_wins_over_an_inflight_marker_read():
    with listener() as (address, server, threads):
        resident, adapter, _ = project(address)
        ticked = Event()

        def read(*_args, **_kwargs):
            ticked.set()
            assert resident._exchange is not None
            assert resident._exchange.done.wait(2)
            return rows(_SELECTION.committed_row())

        adapter.read_sql.side_effect = read

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START and ticked.wait(2)
                send(
                    client,
                    refusal(
                        "projection_failed", [commit("start"), commit("stage")]
                    ),
                )
            remove(server)

        served = threads.submit(wire)
        with pytest.raises(
            ForegroundStartupError, match="projection_failed"
        ) as failed:
            resident.start()
        assert failed.value.foreground is not None
        assert failed.value.foreground.selection == _SELECTION
        assert failed.value.confirmed_effects == (
            commit("start"),
            commit("stage"),
        )
        assert resident.readiness is None
        assert_exact_reads(resident, adapter, 1)
        resident.stop()
        served.result(timeout=3)


def test_broken_exchange_is_unknown_and_cannot_authorize_ep39():
    with listener() as (address, server, threads):
        resident, adapter, owner = project(address)
        adapter.read_sql.return_value = rows()

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START
                client.sendall(b'{"registration":')

        served = threads.submit(wire)
        with pytest.raises(
            ForegroundStartupError, match="start_outcome_unknown"
        ) as failed:
            resident.start()
        assert failed.value.confirmed_effects == ()
        assert resident.uncertain and resident.readiness is None
        with pytest.raises(RuntimeError, match="stop not confirmed"):
            resident.stop()
        served.result(timeout=3)
        server.setblocking(False)
        with pytest.raises(BlockingIOError):
            server.accept()
        owner.stop.assert_called_once()


def test_shutdown_stops_ticks_and_releases_inflight_exchange_without_ep39():
    with listener() as (address, server, threads):
        shutdown = Event()
        resident, adapter, owner = project(address, shutdown=shutdown)
        ticked = Event()

        def pending(*_args, **_kwargs):
            ticked.set()
            return rows()

        adapter.read_sql.side_effect = pending

        def wire():
            with receive(server, "start_loaders") as (_, source, request):
                assert request == _START and ticked.wait(2)
                shutdown.set()
                assert source.read(1) == b""

        served = threads.submit(wire)
        with pytest.raises(ForegroundStartupError, match="startup_stopped"):
            resident.start()
        with pytest.raises(RuntimeError, match="stop not confirmed"):
            resident.stop()
        served.result(timeout=3)
        assert_exact_reads(resident, adapter, 1)
        process = resident.staging.child.process
        assert isinstance(process, Mock)
        process.terminate.assert_not_called()
        owner.stop.assert_called_once()


@pytest.mark.parametrize(
    "bad_read", [RuntimeError("lost read"), "wrong-marker"]
)
def test_bad_read_is_terminal_even_with_successful_ep38(bad_read):
    with listener() as (address, server, threads):
        resident, adapter, owner = project(address)
        if isinstance(bad_read, Exception):
            adapter.read_sql.side_effect = bad_read
        else:
            wrong = _SELECTION.committed_row()
            wrong[-1] = "other-transaction"
            adapter.read_sql.return_value = rows(wrong)

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START
                send(client, success())
            remove(server)

        served = threads.submit(wire)
        with pytest.raises(
            ForegroundStartupError, match="foreground_read_failed"
        ) as failed:
            resident.start()
        assert failed.value.foreground is None
        assert resident.readiness is None
        assert_exact_reads(resident, adapter, 1)
        assert resident._exchange is not None and resident._exchange.done.wait(
            2
        )
        resident.stop()
        served.result(timeout=3)
        owner.bind_atomic_tools.assert_not_called()


def test_owner_read_failure_is_sticky_on_the_held_reader_without_ep38_success():
    with listener() as (address, server, threads):
        resident, adapter, owner = project(address)
        release_reply = Event()
        pins = StartupReadPins(CheckEmptyConfig("checked-layout"))
        assert resident.observe_startup_outcomes(pins) is None
        adapter.read_sql.side_effect = [
            rows(_SELECTION.committed_row()),
            rows(_SELECTION.committed_row()),
            ValueError("Config read refused"),
        ]

        def wire():
            with receive(server, "start_loaders") as (client, _, request):
                assert request == _START and release_reply.wait(3)
                send(client, success())
            remove(server)

        served = threads.submit(wire)
        try:
            marker = resident.start()
            with pytest.raises(
                ForegroundStartupError, match="startup_outcome_read_failed"
            ) as failed:
                resident.observe_startup_outcomes(pins)
            assert failed.value.foreground == marker
            assert failed.value.error["message"] == "Config read refused"
            with pytest.raises(ForegroundStartupError) as stopped:
                resident.observe_startup_outcomes(pins)
            assert stopped.value is failed.value
            assert resident.readiness is None
            _, handle, context = resident._startup_reader
            reads = adapter.read_sql.call_args_list
            assert [read.args[2] for read in reads] == [
                READ_FOREGROUND,
                READ_FOREGROUND,
                READ_STARTUP_CONFIG,
            ]
            assert all(
                read.args[0] is handle and read.kwargs["context"] is context
                for read in reads
            )
        finally:
            release_reply.set()
        assert resident._exchange is not None and resident._exchange.done.wait(
            2
        )
        resident.stop()
        served.result(timeout=3)
        owner.bind_atomic_tools.assert_not_called()
