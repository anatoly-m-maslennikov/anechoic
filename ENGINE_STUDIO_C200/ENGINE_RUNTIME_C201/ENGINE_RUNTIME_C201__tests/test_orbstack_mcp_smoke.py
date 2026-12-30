"""Transport controls for the Studio release MCP smoke harness."""

import csv
import json
import tempfile
import tomllib
from functools import partial
from pathlib import Path
from typing import ClassVar
from unittest import TestCase
from unittest.mock import patch

import httpx
import yaml

from . import local_mcp_tool_gate as local_gate
from . import orbstack_mcp_smoke as smoke
from .local_mcp_atom_effects import DISPOSABLE_OWNER, check_atom_effects
from .stage1_effect_cases import Stage1EffectCases

_PROJECT = "/host/Project A + 東京"
_PEER = "/different host/Project B"
_DECLARATION = "AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"


class RecordingClient:
    instances: ClassVar[list["RecordingClient"]] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.posts = []
        type(self).instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def post(self, *args, **kwargs):
        self.posts.append(
            (args, {**kwargs, "headers": dict(kwargs["headers"])})
        )
        method = kwargs["json"]["method"]
        response = {"result": {}}
        headers = None
        if method == "initialize":
            response = {
                "result": {
                    "serverInfo": {"name": "ANECHOIC Studio"},
                    "protocolVersion": "2025-03-26",
                }
            }
            headers = {"Mcp-Session-Id": "session"}
        elif method == "tools/list":
            response = {
                "result": {
                    "tools": [{"name": name} for name in smoke.REQUIRED_TOOLS]
                }
            }
        elif method == "tools/call":
            response = {"result": self.tool(**kwargs["json"]["params"])}
        elif method not in ("notifications/initialized", "ping"):
            raise AssertionError(f"Unexpected MCP operation: {method}")
        return httpx.Response(
            202 if method == "notifications/initialized" else 200,
            json=response,
            headers=headers,
            request=httpx.Request(
                "POST",
                f"{self.kwargs['base_url']}{args[0]}",
                params=kwargs["params"],
            ),
        )

    def tool(self, name, arguments):
        raise httpx.ReadTimeout("Synthetic missing effect reply")


def _plan():
    """Build synthetic control input without release provenance."""
    cases = {}
    for index, (variant, tool, fields) in enumerate(
        (
            ("query.inline_read_only", "query_run", ("sql", "result_format")),
            (
                "authoring.create",
                smoke.CREATE,
                ("header", "summary", "content"),
            ),
            (
                "status.change",
                smoke.STATUS,
                ("atom_id", "version", "target_status"),
            ),
            ("authoring.derived_revision", smoke.CREATE, ("atom_id",)),
            ("authoring.derived_copy", smoke.CREATE, ("atom_id", "copy")),
        )
    ):
        case_id = f"control-{index}"
        cases[case_id] = {
            "case_id": case_id,
            "input_variant": variant,
            "prior_receipts": [f"control-{index - 1}"] if index else [],
            "endpoint_binding": {"public_tool": tool},
            "argument_fields": fields,
        }
    return Stage1EffectCases(cases=cases, plan_sha256="control")


def _write_carrier(root, atom_id, version, status, content):
    owner = root / DISPOSABLE_OWNER
    ref = atom_id if status == "ready" else f"{atom_id}@{version}-draft"
    parent = owner / ("02_ready" if status == "ready" else "01_draft")
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / f"{ref}-SPEC-DECISION--control.md"
    header = {
        "atom_id": atom_id,
        "container": {"component": "C14"},
        "state": {"status": status, "version": version},
    }
    with path.open("x", encoding="utf-8") as carrier:
        carrier.write(f"---\n{yaml.safe_dump(header)}---\n{content}")
    return path, {
        "source": {
            "path": path.relative_to(root).as_posix(),
            "atom_id": atom_id,
            "version": version,
            "status": status,
            "ref_id": ref,
        }
    }


def _matrix(rows):
    return {
        "structuredContent": {
            "rows": rows,
            "column_count": 1,
            "query_id": "query",
            "has_more": False,
        }
    }


class OrbStackMcpSmokeTransportTests(TestCase):
    def test_disposable_csv_control_requires_utf8_exact_file_only_reply(self):
        """Control for the future generated CSV row, not plan acceptance."""
        columns = ["name", "note"]
        rows = [["Renée", "東京"], ["plain", ""]]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            relative = ".anechoic_tmp/query_results/confirmed.csv"
            path = root / relative
            path.parent.mkdir(parents=True)
            with path.open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream, lineterminator="\r\n").writerows(
                    [columns, *rows]
                )
            checked, raw = smoke._checked_csv_file(
                root,
                {"result_file": {"path": relative, "format": "csv"}},
                columns,
                rows,
            )
            self.assertEqual(checked, path)
            self.assertIn("東京".encode(), raw)
            with self.assertRaisesRegex(RuntimeError, "inline or extra"):
                smoke._checked_csv_file(
                    root,
                    {
                        "result_file": {"path": relative, "format": "csv"},
                        "rows": rows,
                    },
                    columns,
                    rows,
                )

    def test_tool_effects_require_a_generated_plan_before_docker_access(self):
        with self.assertRaisesRegex(
            ValueError, "validated generated Stage 1 plan"
        ):
            smoke.check(
                "must-not-be-inspected",
                "http://studio.test",
                fixture=Path(_PROJECT),
                peer_fixture=Path(_PEER),
                require_tools=True,
            )

    def test_exact_session_json_requires_known_host_paths(self):
        primary = {"project_folder": _PROJECT}
        peer = {"project_folder": _PEER}
        session = {"port": 7777, "projects": [peer, primary]}
        self.assertEqual(
            smoke.session_bindings(
                session, {_PROJECT, _PEER}, expected_port=7777
            ),
            {_PROJECT: primary, _PEER: peer},
        )
        for invalid in (
            {**session, "instance": "private"},
            {**session, "token": "private"},
            {**session, "port": True},
            {**session, "port": 8000},
            {**session, "projects": [primary]},
            {**session, "projects": [primary, primary]},
            {**session, "projects": [primary, {"project_folder": "/peer"}]},
            {
                **session,
                "projects": [primary, {**peer, "instance": "private"}],
            },
            {**session, "projects": [primary, {**peer, "token": "private"}]},
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaises(RuntimeError),
            ):
                smoke.session_bindings(
                    invalid, {_PROJECT, _PEER}, expected_port=7777
                )

    def test_packaged_settings_round_trip_quoted_runtime_to_host_paths(self):
        native = '/native/Project "C"'
        folders = {"/project": _PROJECT, "/peer": _PEER, native: native}
        expected = {
            "enabled_projects": list(folders),
            "mcp_project_folders": folders,
        }
        self.assertEqual(
            tomllib.loads(smoke.studio_settings(folders)), expected
        )
        for port in (1, 7777, 18870, 65535):
            self.assertEqual(
                tomllib.loads(smoke.studio_settings(folders, mcp_port=port)),
                {**expected, "mcp_port": port},
            )
        for port in (0, -1, 65536, True, 7777.0, "7777"):
            with (
                self.subTest(port=port),
                self.assertRaisesRegex(ValueError, "mcp_port"),
            ):
                smoke.studio_settings(folders, mcp_port=port)

    def test_smoke_validates_explicit_host_projects_before_requests(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            fixture, peer = root / "Project A + 東京", root / "Peer Project 汉"
            fixture.mkdir()
            peer.mkdir(parents=True)
            session = {
                "port": 7777,
                "projects": [
                    {"project_folder": str(fixture)},
                    {"project_folder": str(peer)},
                ],
            }
            with (
                patch.object(
                    smoke.subprocess,
                    "check_output",
                    return_value=json.dumps(session),
                ) as read,
                patch.object(smoke, "check_session") as request,
            ):
                smoke.check(
                    "candidate",
                    "http://studio.test",
                    fixture=fixture,
                    peer_fixture=peer,
                )
                self.assertEqual(
                    [call.args[0] for call in request.call_args_list],
                    [str(fixture), str(peer)],
                )
                request.reset_mock()
                read.return_value = json.dumps({**session, "port": 8000})
                with self.assertRaisesRegex(
                    RuntimeError, "issued transport port"
                ):
                    smoke.check(
                        "candidate",
                        "http://studio.test",
                        fixture=fixture,
                        peer_fixture=peer,
                    )
                request.assert_not_called()
                read.return_value = json.dumps(
                    {
                        **session,
                        "projects": list(reversed(session["projects"])),
                    }
                )
                with self.assertRaisesRegex(
                    RuntimeError, "changed enabled Project order"
                ):
                    smoke.check(
                        "candidate",
                        "http://studio.test",
                        fixture=fixture,
                        peer_fixture=peer,
                    )
                request.assert_not_called()
                session["projects"][0]["project_folder"] = "/peer"
                read.return_value = json.dumps(session)
                with self.assertRaisesRegex(
                    RuntimeError, "exact independent Projects"
                ):
                    smoke.check(
                        "candidate",
                        "http://studio.test",
                        fixture=fixture,
                        peer_fixture=peer,
                    )
                request.assert_not_called()

    def local_gate_folders(self, command, binder):
        binder.__enter__.return_value.bind.assert_called_once_with(
            ("127.0.0.1", 0)
        )
        binder.__exit__.assert_called_once()
        self.assertNotIn("--port", command)
        settings_path = Path(command[command.index("--settings") + 1])
        settings = tomllib.loads(settings_path.read_text(encoding="utf-8"))
        folders = [
            str(settings_path.parent / name) for name in ("project", "peer")
        ]
        self.assertEqual(
            settings,
            {
                "enabled_projects": folders,
                "mcp_port": 18870,
                "mcp_project_folders": dict(
                    zip(folders, folders, strict=True)
                ),
            },
        )
        return folders

    def publish_local_session(self, state, folders, control):
        projects = [{"project_folder": path} for path in folders]
        record = {
            "port": 7777 if control == "wrong-port" else 18870,
            "projects": projects,
        }
        if control == "extra-session-field":
            record["instance_id"] = "not-a-public-field"
        if control == "extra-project-field":
            projects[0]["runtime_id"] = "not-a-public-field"
        if control == "reversed":
            projects.reverse()
        path = state / "session.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        wrong_modes = {"missing-owner-write": 0o400, "group-read": 0o640}
        path.chmod(wrong_modes.get(control, 0o600))
        if control == "pending-while-serving":
            path.with_suffix(".pending").touch()

    def check_local_gate_session(self, control, error, *, calls):
        with (
            tempfile.TemporaryDirectory() as scratch,
            patch.object(local_gate.socket, "socket") as socket,
            patch.object(local_gate.subprocess, "Popen") as popen,
            patch.object(local_gate, "check_session") as request,
            patch.object(local_gate, "stop") as stop,
        ):
            root = Path(scratch)
            binder = socket.return_value
            binder.__enter__.return_value.getsockname.return_value = (
                "127.0.0.1",
                18870,
            )
            child = popen.return_value
            child.poll.return_value = None
            state = None

            def launch(command, **_kwargs):
                nonlocal state
                folders = self.local_gate_folders(command, binder)
                state = Path(command[command.index("--state") + 1])
                self.publish_local_session(state, folders, control)
                return child

            def reap(process):
                self.assertIs(process, child)
                assert state is not None
                if control != "session-after-stop":
                    (state / "session.json").unlink()
                pending = state / "session.pending"
                if control == "pending-after-stop":
                    pending.touch()
                else:
                    pending.unlink(missing_ok=True)
                return 0

            popen.side_effect, stop.side_effect = launch, reap
            evidence = root / "evidence"
            if error is None:
                local_gate.check(root / "package", evidence)
            else:
                with self.assertRaisesRegex(RuntimeError, error):
                    local_gate.check(root / "package", evidence)
            self.assertEqual(
                [call.args[1] for call in request.call_args_list],
                ["http://127.0.0.1:18870"] * calls,
            )
            self.assertEqual((evidence / "launcher.exit").read_text(), "0\n")
            popen.assert_called_once()
            stop.assert_called_once_with(child)

    def test_local_gate_passes_one_disposable_port_and_checks_readback(self):
        self.check_local_gate_session("valid", None, calls=2)
        self.check_local_gate_session(
            "wrong-port", "issued transport port", calls=0
        )

    def test_local_gate_refuses_invalid_session_records_and_residue(self):
        controls = (
            ("extra-session-field", "return a transport session", 0),
            ("extra-project-field", "exact Project transport binding", 0),
            ("reversed", "changed enabled Project order", 0),
            ("missing-owner-write", "must have mode 0600", 0),
            ("group-read", "must have mode 0600", 0),
            ("pending-while-serving", r"session\.pending", 2),
            ("session-after-stop", r"session\.json", 2),
            ("pending-after-stop", r"session\.pending", 2),
        )
        for control, error, calls in controls:
            with self.subTest(control=control):
                self.check_local_gate_session(control, error, calls=calls)

    def test_client_session_ids_are_unique_and_host_path_is_url_encoded(self):
        RecordingClient.instances.clear()
        with patch.object(smoke.httpx, "Client", RecordingClient):
            for folder in (_PROJECT, _PROJECT, _PEER):
                smoke.check_session(folder, "http://studio.test")
        ids = set()
        for client, folder in zip(
            RecordingClient.instances, (_PROJECT, _PROJECT, _PEER), strict=True
        ):
            for args, kwargs in client.posts:
                url = httpx.URL(
                    f"http://studio.test{args[0]}", params=kwargs["params"]
                )
                self.assertEqual(url.params["project_folder"], folder)
                self.assertIn(b"project_folder=%2F", url.query)
            ids.add(client.posts[0][1]["params"]["session_id"])
        self.assertEqual(len(ids), 3)

    def test_routes_with_transport_only_and_does_not_retry_uncertain_write(
        self,
    ):
        RecordingClient.instances.clear()

        def effect(request):
            request(
                "tools/call",
                number=10,
                params={"name": smoke.STATUS, "arguments": {}},
            )

        with (
            patch.object(smoke.httpx, "Client", RecordingClient),
            self.assertRaises(httpx.ReadTimeout),
        ):
            smoke.check_session(
                _PROJECT, "http://studio.test", check_local_effects=effect
            )

        (client,) = RecordingClient.instances
        timeout = client.kwargs["timeout"]
        self.assertEqual(
            (timeout.connect, timeout.read, timeout.write, timeout.pool),
            (5.0, None, 5.0, 5.0),
        )
        self.assertEqual(
            [kwargs["json"]["method"] for _, kwargs in client.posts],
            [
                "initialize",
                "notifications/initialized",
                "ping",
                "tools/list",
                "tools/call",
            ],
        )
        initialize = client.posts[0][1]
        session_id = initialize["params"]["session_id"]
        self.assertTrue(session_id)
        self.assertNotEqual(session_id, "session")
        self.assertNotIn("Mcp-Session-Id", initialize["headers"])
        for index, (args, kwargs) in enumerate(client.posts):
            self.assertEqual(args, ("/anechoic/mcp",))
            self.assertEqual(
                kwargs["params"],
                {"project_folder": _PROJECT, "session_id": session_id},
            )
            self.assertNotIn("authorization", httpx.Headers(kwargs["headers"]))
            if index:
                self.assertEqual(
                    kwargs["headers"]["Mcp-Session-Id"], "session"
                )
                self.assertEqual(
                    kwargs["headers"]["MCP-Protocol-Version"], "2025-03-26"
                )
        write = client.posts[-1][1]
        self.assertEqual(write["json"]["params"]["name"], smoke.STATUS)
        self.assertEqual(write["headers"]["Mcp-Session-Id"], "session")
        self.assertNotIn("timeout", write)

    def test_five_generated_effects_use_inline_rows_and_actual_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            (root / _DECLARATION).touch()
            plan = _plan()
            calls = []
            original = "AN-S-9871"
            copied = "AN-S-9872"

            def tool(name, arguments):
                calls.append(name)
                if name == "query_run":
                    self.assertEqual(arguments["result_format"], "json_matrix")
                    value = f"/project/{_DECLARATION}" + "é" * 2048
                    self.assertGreater(len(value.encode()), 4096)
                    return _matrix([[value]])
                if "header" in arguments:
                    nonlocal content, draft_path
                    content = arguments["content"]
                    draft_path, payload = _write_carrier(
                        root, original, 1, "draft", content
                    )
                elif name == smoke.STATUS:
                    self.assertEqual(
                        arguments,
                        {
                            "atom_id": original,
                            "version": 1,
                            "target_status": "ready",
                        },
                    )
                    self.assertIsNotNone(draft_path)
                    assert draft_path is not None
                    draft_path.unlink()
                    _write_carrier(root, original, 1, "ready", content)
                    payload = {"ref_id": f"{original}@1"}
                else:
                    self.assertEqual(arguments["atom_id"], f"{original}@1")
                    atom_id, version = (
                        (copied, 1) if arguments.get("copy") else (original, 2)
                    )
                    _, payload = _write_carrier(
                        root, atom_id, version, "draft", content
                    )
                return {"structuredContent": payload}

            content = ""
            draft_path = None
            with (
                patch.object(smoke.httpx, "Client", RecordingClient),
                patch.object(RecordingClient, "tool", side_effect=tool),
            ):
                ids = smoke.check_session(
                    str(root),
                    "http://studio.test",
                    runtime_root="/project",
                    stage1_cases=plan,
                    check_local_effects=partial(
                        check_atom_effects, root, stage1_cases=plan
                    ),
                )
            self.assertEqual(ids, {original, copied})
            self.assertEqual(
                calls,
                [
                    "query_run",
                    smoke.CREATE,
                    smoke.STATUS,
                    smoke.CREATE,
                    smoke.CREATE,
                ],
            )
            self.assertEqual(
                plan.receipt()["verified_case_ids"], list(plan.cases)
            )

    def test_wrong_project_rows_block_lifecycle_before_first_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            (root / _DECLARATION).touch()
            plan = _plan()
            with (
                patch.object(smoke.httpx, "Client", RecordingClient),
                patch.object(
                    RecordingClient,
                    "tool",
                    return_value=_matrix(
                        [[f"/peer/{_DECLARATION}" + "é" * 2048]]
                    ),
                ),
                self.assertRaisesRegex(
                    RuntimeError, "exact selected Project rows"
                ),
            ):
                smoke.check_session(
                    str(root),
                    "http://studio.test",
                    stage1_cases=plan,
                    runtime_root="/project",
                    check_local_effects=lambda _request: self.fail(
                        "inline failure allowed a lifecycle write"
                    ),
                )
            self.assertEqual(plan.verified, [])

    def test_peer_query_requires_its_exact_fixture_rows_and_no_authored_files(
        self,
    ):
        with tempfile.TemporaryDirectory() as temporary:
            peer = Path(temporary).resolve(strict=True)
            (peer / _DECLARATION).touch()
            rows = [
                [f"/peer/{_DECLARATION}"],
                [f"/peer/{smoke.STUDIO_CARRIER.as_posix()}"],
            ]
            authors = {"AN-S-9871", "AN-S-9872"}
            request = partial(
                smoke.check_peer_absence,
                authors,
                peer_root=peer,
                wire_root="/peer",
            )
            request(
                lambda *_args, **_kwargs: httpx.Response(
                    200, json={"result": _matrix(rows)}
                )
            )
            with self.assertRaisesRegex(
                RuntimeError, "exact selected Project rows"
            ):
                request(
                    lambda *_args, **_kwargs: httpx.Response(
                        200, json={"result": _matrix([])}
                    )
                )
            _write_carrier(peer, "AN-S-9872", 1, "draft", "leaked")
            with self.assertRaisesRegex(
                RuntimeError, "authored in another Project"
            ):
                request(
                    lambda *_args, **_kwargs: httpx.Response(
                        200, json={"result": _matrix(rows)}
                    )
                )
