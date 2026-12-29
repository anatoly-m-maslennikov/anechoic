"""Transport controls for the Studio release MCP smoke harness."""

import csv
import tempfile
from functools import partial
from pathlib import Path
from typing import ClassVar
from unittest import TestCase
from unittest.mock import patch

import httpx
import yaml

from . import orbstack_mcp_smoke as smoke
from .local_mcp_atom_effects import DISPOSABLE_OWNER, check_atom_effects
from .stage1_effect_cases import Stage1EffectCases

_PROJECT = {"root": "/project", "instance": "instance", "token": "token"}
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
            request=httpx.Request("POST", "http://studio.test/mcp"),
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
                require_tools=True,
            )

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
        for args, kwargs in client.posts:
            self.assertEqual(args, ("/mcp",))
            self.assertEqual(
                kwargs["params"], {"root": "/project", "instance": "instance"}
            )
            self.assertEqual(
                kwargs["headers"]["Authorization"], "Bearer token"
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
                    _PROJECT,
                    "http://studio.test",
                    project_host_path=root,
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
                    _PROJECT,
                    "http://studio.test",
                    stage1_cases=plan,
                    project_host_path=root,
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
