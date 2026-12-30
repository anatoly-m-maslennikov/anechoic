"""Exercise the private C211 startup pipes independently of C201."""

import json
import os
import secrets
import select
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

import pytest
from pydantic import BaseModel, Field

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211 import (
    _loader_start,
)


class _Credential(BaseModel, strict=True, extra="forbid", frozen=True):
    socket_path: Path
    instance_id: str
    component: Literal["C209"]
    token: str = Field(repr=False)
    operations: tuple[str, ...]


def _project(root, name):
    folder = root / name
    binding = {
        "project": name,
        "runtime": "studio",
        "instance_id": str(uuid4()),
        "database": "project",
        "storage_id": str(uuid4()),
        "target": "project-db",
        "original_component": "C211",
    }
    return {
        "folder": str(folder),
        "manifest": "manifest-" + name,
        "roots": [str(folder / "z"), str(folder / "a")],
        "project_declaration": str(folder / "project.md")
        if name == "beta"
        else None,
        "opening": dict(
            binding, operation="open_write", authority_ref=name + "/open"
        ),
        "statement": dict(
            binding,
            operation="load_anechoic",
            authority_ref=name + "/statement",
        ),
        "batch": dict(
            binding, operation="load_anechoic", authority_ref=name + "/batch"
        ),
        "credential": {
            "token": secrets.token_urlsafe(32),
            "operations": [
                "execute_query",
                "open_database",
                "execute_query_batch",
            ],
        },
    }


def _launch(root, *projects):
    return {
        "launch_id": "launch",
        "watcher_id": "watcher",
        "c202_socket": str(root / "db.sock"),
        "server_instance": str(uuid4()),
        "projects": list(projects),
    }


def _cli(address):
    return subprocess.Popen(
        [sys.executable, "-B", "-m", _loader_start.__name__],
        env={**os.environ, "ANECHOIC_C211_SOCKET": str(address)},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _line(value):
    return (json.dumps(value) + "\n").encode("utf-8")


def test_admission_preserves_grants_and_order(tmp_path, monkeypatch):
    rows = [_project(tmp_path, name) for name in ("beta", "alpha")]
    launch = _loader_start._Launch.model_validate(_launch(tmp_path, *rows))
    opened = []

    def open_(self, route, request, *, effectful, verify):
        row = rows[len(opened)]
        assert route == "/open_database" and not effectful
        assert vars(self._context) == row["opening"]
        assert self._credential.socket_path == Path(launch.c202_socket)
        assert self._credential.component == "C209"
        assert self._credential.instance_id == row["opening"]["instance_id"]
        assert self._credential.token == row["credential"]["token"]
        assert self._credential.operations == tuple(
            row["credential"]["operations"]
        )
        assert request == {
            **row["opening"],
            "mode": "RW",
            "invocation_id": f"launch/writer/{len(opened)}",
        }
        opened.append(request)
        reply = dict(request, connection_id=f"native-{len(opened)}")
        assert verify(reply, request)
        return reply

    monkeypatch.setattr(C209Adapter, "_call", open_)
    admitted = _loader_start._admit(launch)
    assert len(opened) == len(admitted) == 2
    for row, project in zip(rows, admitted, strict=True):
        assert (
            project.folder == row["folder"]
            and project.manifest == row["manifest"]
        )
        assert project.admission.roots == tuple(row["roots"])
        assert (
            project.admission.project_declaration == row["project_declaration"]
        )
        assert project.server_instance == launch.server_instance
        assert project.startup_id == launch.launch_id
        assert type(project.statement_grant) is AdmissionContext
        assert type(project.batch_grant) is BatchAdmissionContext
        assert vars(project.statement_grant) == row["statement"]
        assert vars(project.batch_grant) == row["batch"]


def test_raw_launch_rejects_overlap_before_any_database_request(
    tmp_path, monkeypatch
):
    outer = _project(tmp_path, "outer")
    inner = _project(Path(outer["folder"]), "inner")
    outer["roots"] = [outer["folder"]]
    outer["checkpoint"] = {
        "opening": dict(
            outer["opening"],
            operation="open_read",
            authority_ref="outer/read-open",
        ),
        "statement": dict(
            outer["statement"],
            operation="read_sql",
            authority_ref="outer/read",
        ),
        "prefix": "OUT-",
    }
    launch = _loader_start._Launch.model_validate(
        _launch(tmp_path, outer, inner)
    )
    monkeypatch.setattr(
        C209Adapter,
        "_call",
        lambda *_args, **_kwargs: pytest.fail("unexpected native dispatch"),
    )
    with pytest.raises(ValueError, match="watch coverage overlaps"):
        _loader_start._admit(launch)


@pytest.mark.parametrize(
    "case",
    [
        "top-key",
        "row-key",
        "credential-key",
        "context-key",
        "no-field",
        "nested-duplicate",
        "relative",
        "truncated",
        "open-failure",
    ],
)
def test_cli_refuses_bad_launch_without_ready_or_bearer(tmp_path, case):
    row = _project(tmp_path, "alpha")
    launch = _launch(tmp_path, row)
    if case == "top-key":
        launch["extra"] = True
    elif case == "row-key":
        row["extra"] = True
    elif case == "credential-key":
        row["credential"]["component"] = "C209"
    elif case == "context-key":
        row["batch"]["extra"] = "must not accept"
    elif case == "no-field":
        del row["project_declaration"]
    elif case == "relative":
        launch["c202_socket"] = "relative.sock"
    payload = _line(launch)
    if case == "truncated":
        payload = payload.removesuffix(b"\n")
    elif case == "nested-duplicate":
        payload = payload.replace(b'"token":', b'"token":"extra", "token":', 1)
    address = tmp_path / "loader.sock"
    with _cli(address) as child:
        stdout, stderr = child.communicate(payload, timeout=10)
    assert child.returncode != 0 and stdout == b""
    assert b"C211 could not" in stderr
    assert row["credential"]["token"].encode() not in stderr
    assert not address.exists()


def _confirm_with_pipes_open(address, launch, expected_writers):
    with _cli(address) as child:
        assert (
            child.stdin is not None
            and child.stdout is not None
            and child.stderr is not None
        )
        try:
            child.stdin.write(_line(launch))
            child.stdin.flush()
            assert select.select([child.stdout], [], [], 10)[0], (
                "No C211 launch confirmation"
            )
            positive = child.stdout.readline()
            assert positive.endswith(b"\n"), (
                "Incomplete C211 launch confirmation"
            )
            reply = json.loads(positive)
            assert reply == {
                "launch_id": launch["launch_id"],
                "watcher_id": launch["watcher_id"],
                "server_instance": launch["server_instance"],
                "writers": expected_writers(reply),
            }
            assert address.is_socket() and child.poll() is None
            assert select.select([child.stdout], [], [], 3)[0], (
                "C211 stdout did not close"
            )
            assert child.stdout.read() == b""
            with pytest.raises(BrokenPipeError):
                os.write(child.stdin.fileno(), b"unexpected second request\n")
            child.terminate()
            assert child.wait(timeout=5) == 0, child.stderr.read()
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
    assert not address.exists()


def test_cli_confirms_on_its_only_listener_and_closes_both_pipes():
    with TemporaryDirectory(dir="/tmp") as directory:
        root = Path(directory)
        _confirm_with_pipes_open(
            root / "loader.sock", _launch(root), lambda _: []
        )


@pytest.mark.skipif(
    not os.environ.get("C211_TEST_C202_BINARY"),
    reason="requires pinned native C202",
)
def test_cli_opens_ordered_writers_against_native_c202():
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.ANECHOIC_LOADER_C211__tests.c211_process import (
        _running_server,
    )

    binary = Path(os.environ["C211_TEST_C202_BINARY"]).resolve(strict=True)
    with TemporaryDirectory(dir="/tmp") as directory:
        root = Path(directory).resolve()
        projects = [_project(root, name) for name in ("beta", "alpha")]
        launch = _launch(root, *projects)
        socket_path = Path(launch["c202_socket"])
        config = {
            "server_instance": launch["server_instance"],
            "create_database": [],
            "open_database": [],
            "execute_query": [],
        }
        provisioning = []
        for row in projects:
            opening = row["opening"]
            database = str(root / (opening["project"] + ".duckdb"))
            owner = {"caller": "C209", "bearer": row["credential"]["token"]}
            create = dict(
                opening,
                operation="provision_database",
                original_component="C201",
                authority_ref=opening["project"] + "/create",
            )
            config["create_database"].append(
                dict(create, **owner, path=database)
            )
            config["open_database"].append(
                dict(opening, **owner, path=database, mode="RW")
            )
            for key in ("statement", "batch"):
                grant: dict[str, object] = dict(
                    row[key],
                    **owner,
                    mode="RW",
                    open_authority_ref=opening["authority_ref"],
                )
                if key == "batch":
                    grant["internal_batch"] = True
                config["execute_query"].append(grant)
            credential = _Credential(
                socket_path=socket_path,
                component="C209",
                token=owner["bearer"],
                instance_id=create["instance_id"],
                operations=("create_database",),
            )
            provisioning.append(
                C209Adapter(
                    socket_path,
                    AdmissionContext(**create),
                    credential=credential,
                    server_instance=launch["server_instance"],
                )
            )
        grants = root / "grants.json"
        fd = os.open(grants, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(_line(config))

        def receipts(reply):
            ids = [row["connection_id"] for row in reply["writers"]]
            assert len(set(ids)) == 2 and all(ids)
            return [
                {
                    **{
                        key: row["opening"][key]
                        for key in (
                            "database",
                            "storage_id",
                            "project",
                            "runtime",
                            "instance_id",
                            "original_component",
                        )
                    },
                    "invocation_id": f"launch/writer/{index}",
                    "connection_id": ids[index],
                    "mode": "RW",
                }
                for index, row in enumerate(projects)
            ]

        with _running_server(binary, root, socket_path, grants):
            for index, adapter in enumerate(provisioning):
                adapter.provision_database(f"provision-{index}")
            _confirm_with_pipes_open(root / "loader.sock", launch, receipts)
