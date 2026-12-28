"""C211's injected launch boundary, real socket and watcher-to-loader flow."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Event
from typing import Literal
from unittest.mock import Mock

import pytest
from pydantic import BaseModel, Field

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)
from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    RawFileEvent,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211 import (
    _registration,
    _resident,
    _watcher,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_endpoints import (
    RemovalEvidence,
    StartExpectation,
    project_binding,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    CommitReceipt,
    PipelineReply,
    Scope,
    StagingCommit,
    WatcherAdmission,
)


class _Credential(BaseModel, strict=True, extra="forbid", frozen=True):
    socket_path: Path
    instance_id: str
    component: Literal["C209"]
    token: str = Field(repr=False)
    operations: tuple[str, ...]


def _project(root: Path) -> _registration.AdmittedProject:
    scope = Scope("project", "studio", "instance")
    binding = {
        **asdict(scope),
        "database": str(root / ".anechoic_runtime" / "project.duckdb"),
        "storage_id": "storage",
        "original_component": "C211",
    }
    grant = {**binding, "target": "C202"}
    socket_path = root / "db.sock"
    credential = _Credential(
        socket_path=socket_path,
        instance_id=scope.instance_id,
        component="C209",
        token="private-" + token_urlsafe(16),
        operations=("open_database", "execute_query", "execute_query_batch"),
    )
    adapter = C209Adapter(
        socket_path,
        AdmissionContext(
            **grant, operation="open_write", authority_ref="private-opening"
        ),
        credential=credential,
        server_instance="server",
    )
    writer = Connection(
        **binding,
        invocation_id="open",
        connection_id="writer",
        mode="RW",
        _owner=adapter._owner,
    )
    admission = WatcherAdmission(scope, "watcher", (str(root / ".anechoic"),))
    return _registration.AdmittedProject(
        admission.roots[0],
        "manifest",
        admission,
        "server",
        adapter,
        writer,
        AdmissionContext(
            **grant,
            operation="load_anechoic",
            authority_ref="private-statement",
        ),
        BatchAdmissionContext(
            **grant, operation="load_anechoic", authority_ref="private-batch"
        ),
    )


def _connect(address: Path) -> socket.socket:
    peer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    peer.settimeout(3)
    try:
        peer.connect(str(address))
    except BaseException:
        peer.close()
        raise
    return peer


def _send(peer, method, folder, context):
    peer.sendall(
        (
            json.dumps(
                {"method": method, "folder": folder, "context": context}
            )
            + "\n"
        ).encode()
    )


def _reply(peer):
    with peer.makefile("rb") as stream:
        record = stream.readline()
        assert record.endswith(b"\n")
        assert b"private-" not in record
        return json.loads(record)


def test_resident_confirms_before_serving_then_drains_and_shuts_down(
    monkeypatch,
):
    """Start installs watches, idle serving drains, and stop removes one Project."""
    observer = Mock()
    observer_factory = Mock(return_value=observer)
    monkeypatch.setattr(_watcher, "FileObserver", observer_factory)
    entered_confirmation, confirm, foreground, continuous = (
        Event() for _ in range(4)
    )
    requests = []

    def stage(_adapter, writer, _watcher_admission, request, **_grants):
        requests.append(request)
        (foreground if request.phase == "foreground" else continuous).set()
        start = CommitReceipt(
            writer.connection_id, request.attempt_id + "/start", "commit-start"
        )
        settled = CommitReceipt(
            writer.connection_id, request.attempt_id + "/stage", "commit-stage"
        )
        return PipelineReply(
            StagingCommit(request, settled, (), (start, settled)),
            confirmed_effects=(start, settled),
        )

    monkeypatch.setattr(_registration, "load_anechoic", stage)

    def confirm_started():
        observer_factory.assert_called_once_with()
        observer.schedule.assert_not_called()
        entered_confirmation.set()
        assert confirm.wait(3)

    with (
        TemporaryDirectory(dir="/tmp") as temporary,
        ThreadPoolExecutor(1) as pool,
    ):
        root = Path(temporary)
        address = root / "loader.sock"
        project = _project(root)
        changed = Path(project.folder) / "carrier.md"
        monkeypatch.setattr(
            _registration.FileCapture,
            "initial_paths",
            lambda _: (str(changed),),
        )
        env = {"ANECHOIC_C211_SOCKET": str(address)}
        owner = _resident.ResidentLoader("watcher", (project,))
        start = StartExpectation(
            project_binding(project), "start-1", "generation-1"
        )
        run = pool.submit(owner.run, confirm_started, environ=env)
        try:
            assert entered_confirmation.wait(3)
            with _connect(address) as peer:
                _send(peer, "start_loaders", project.folder, asdict(start))
                assert not foreground.wait(0.05)
                confirm.set()
                reply = _reply(peer)
            assert reply["registration"]["attempt_id"] == "start-1"
            assert (
                reply["staging"]["result"]["database_commit"]["transaction_id"]
                == "start-1/stage"
            )
            assert observer.schedule.call_count == 1
            _, emit = observer.schedule.call_args.args
            emit(RawFileEvent("modified", bytes(changed), b"", False, False))
            assert continuous.wait(3)
            assert requests[1].previous_generation == "generation-1"
            assert [change.path for change in requests[1].changes] == [
                str(changed)
            ]

            with _connect(address) as peer:
                _send(peer, "load_anechoic", project.folder, {})
                assert _reply(peer)["error"]["code"] == "invalid_input"
            remove = RemovalEvidence(start.project, "start-1", "stop-1")
            with _connect(address) as peer:
                _send(peer, "stop_loaders", project.folder, asdict(remove))
                assert _reply(peer)["removal"]["invocation_id"] == "stop-1"
            observer.unschedule.assert_called_once()
            observer.close.assert_not_called()
        finally:
            confirm.set()
            owner.request_shutdown()
            owner.request_shutdown()
            run.result(timeout=3)
        assert not address.exists()
        assert len(requests) == 2
        observer.close.assert_called_once_with()
        with pytest.raises(RuntimeError, match="single-use"):
            owner.run(confirm_started, environ=env)


def test_resident_rejects_incoherent_roster_before_watcher_or_socket(
    monkeypatch,
):
    observer = Mock()
    monkeypatch.setattr(_watcher, "FileObserver", observer)
    confirm = Mock()
    with TemporaryDirectory(dir="/tmp") as temporary:
        root = Path(temporary)
        address = root / "loader.sock"
        project = _project(root)
        foreign = replace(
            project, admission=replace(project.admission, watcher_id="other")
        )
        owner = _resident.ResidentLoader("watcher", (foreign,))
        with pytest.raises(ValueError, match="another watcher"):
            owner.run(confirm, environ={"ANECHOIC_C211_SOCKET": str(address)})
        assert not address.exists()
    observer.assert_not_called()
    confirm.assert_not_called()


def test_resident_does_not_replace_an_existing_socket_path(monkeypatch):
    observer = Mock()
    monkeypatch.setattr(_watcher, "FileObserver", Mock(return_value=observer))
    confirm = Mock()
    with TemporaryDirectory(dir="/tmp") as temporary:
        address = Path(temporary) / "loader.sock"
        address.write_text("already owned", encoding="utf-8")
        owner = _resident.ResidentLoader("watcher", ())
        with pytest.raises(OSError):
            owner.run(confirm, environ={"ANECHOIC_C211_SOCKET": str(address)})
        assert address.read_text(encoding="utf-8") == "already owned"
    observer.close.assert_called_once_with()
    confirm.assert_not_called()
