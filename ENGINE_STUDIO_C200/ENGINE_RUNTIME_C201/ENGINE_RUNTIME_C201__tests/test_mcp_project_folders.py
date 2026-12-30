"""C201 controls for the trusted MCP host-folder launch mapping."""

import json
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from pydantic import BaseModel

from .. import service_children
from ..project_discovery import discover_enabled_projects

_DISCOVERY = "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.project_discovery"
_LAUNCHER = "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.runtime_start__shared"
_CHECKOUT = Path(__file__).resolve().parents[3]


class _FixtureRecord(BaseModel, strict=True, extra="forbid"):
    pass


class _Scope(_FixtureRecord):
    instance_id: str


class _Admission(_FixtureRecord):
    project_root: Path
    scope: _Scope


class _Owner(_FixtureRecord):
    admission: _Admission


class HostFolderTests(TestCase):
    def discover(self, source):
        with TemporaryDirectory() as temporary:
            settings = Path(temporary).resolve() / "settings.toml"
            settings.write_text(source, encoding="utf-8")
            return discover_enabled_projects(
                settings, require_mcp_folders=True
            )

    def test_distinct_host_folders_preserve_runtime_root_and_order(self):
        source = (
            'enabled_projects = ["/project", "/peer"]\n'
            "[mcp_project_folders]\n"
            '"/peer" = "/Users/me/work/Peer 汉"\n'
            '"/project" = "/Users/me/work/Project A"\n'
        )
        with patch(
            f"{_DISCOVERY}.declaration_selection",
            side_effect=lambda root, *, host_folder: (root, host_folder),
        ):
            self.assertEqual(
                self.discover(source),
                (
                    (Path("/project"), "/Users/me/work/Project A"),
                    (Path("/peer"), "/Users/me/work/Peer 汉"),
                ),
            )

    def verify_launch_refusal(self, base, source, expected):
        state = base / "state"
        state.mkdir(mode=0o700)
        package = base / "package"
        package.mkdir()
        (package / "atoms").symlink_to(
            _CHECKOUT / "_anechoic_anechoic/ENGINE_STUDIO_C200",
            target_is_directory=True,
        )
        for name in ("project", "peer", "other"):
            root = base / name
            root.mkdir()
            source = source.replace(f'"/{name}"', json.dumps(str(root)))
        settings = base / "settings.toml"
        settings.write_text(source, encoding="utf-8")
        reply = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                _LAUNCHER,
                "--settings",
                str(settings),
                "--state",
                str(state),
                "--package",
                str(package),
            ],
            cwd=_CHECKOUT,
            env={
                **os.environ,
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPATH": str(_CHECKOUT),
            },
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(reply.returncode, 1, reply.stderr)
        self.assertIn(expected, reply.stderr.splitlines()[-1])
        self.assertIn("discover_projects failed", reply.stderr)
        self.assertNotIn("admit_projects", reply.stderr)
        self.assertNotIn("start_database", reply.stderr)
        self.assertEqual(list(state.iterdir()), [])

    def test_unsafe_or_incomplete_mapping_refuses_before_opening_projects(
        self,
    ):
        prefix = 'enabled_projects = ["/project", "/peer"]\n'
        table = "[mcp_project_folders]\n"
        cases = (
            "",
            table + '"/project" = "/host/A"\n',
            table + '"/project" = "/host/A"\n"/peer" = "/host/A"\n',
            table + '"/project" = "/host/A"\n"/other" = "/host/B"\n',
            table + '"/project" = "relative"\n"/peer" = "/host/B"\n',
            table + '"/project" = "/host/../A"\n"/peer" = "/host/B"\n',
            table + '"/project" = "/host/A/"\n"/peer" = "/host/B"\n',
            table + '"/project" = "/host/A"\n"/project" = "/host/B"\n',
        )
        for index, row in enumerate(cases):
            message = (
                "Cannot overwrite a value"
                if index == len(cases) - 1
                else "Expected one explicit mcp_project_folders host path per enabled Project"
            )
            with self.subTest(row=row), TemporaryDirectory(dir="/tmp") as root:
                self.verify_launch_refusal(
                    Path(root).resolve(), prefix + row, message
                )
        with TemporaryDirectory(dir="/tmp") as root:
            self.verify_launch_refusal(
                Path(root).resolve(),
                prefix
                + table
                + '"/peer" = "/host/Peer 汉"\n"/project" = "/host/Project A"\n',
                "Enabled Project requires exactly one root Project Declaration",
            )

    def test_only_mcp_child_receives_authoritative_host_binding(self):
        owner = _Owner(
            admission=_Admission(
                project_root=Path("/project"),
                scope=_Scope(instance_id="instance-a"),
            ),
        )
        bindings = ((owner, "private-token"),)
        process = Mock(spec=service_children.subprocess.Popen)
        with (
            patch.dict(os.environ, {"ANECHOIC_MCP_BINDINGS": "misdirected"}),
            patch.object(
                service_children, "tool_bridge", return_value=nullcontext(1234)
            ) as bridge,
            patch.object(service_children, "_await_health") as health,
            patch.object(
                service_children.subprocess, "Popen", return_value=process
            ) as launch,
            service_children.start_services(
                owner,
                project_bindings=bindings,
                project_folders={"/project": "/host/A"},
                tools={"instance-a": object()},
            ) as (backend, mcp),
        ):
            self.assertEqual(mcp.project_folders, ("/host/A",))
            self.assertEqual(backend.project_folders, ())
        self.assertEqual(
            [call.args[0] for call in health.call_args_list],
            ["Backend", "MCP"],
        )
        self.assertEqual(bridge.call_args.args, (bindings,))
        backend_env, mcp_env = (
            call.kwargs["env"] for call in launch.call_args_list
        )
        self.assertNotIn("ANECHOIC_MCP_BINDINGS", backend_env)
        self.assertNotIn("ANECHOIC_TOOL_PORT", mcp_env)
        self.assertEqual(backend_env["ANECHOIC_TOOL_PORT"], "1234")
        self.assertEqual(
            json.loads(mcp_env["ANECHOIC_MCP_BINDINGS"]),
            {
                "/host/A": {
                    "root": "/project",
                    "instance": "instance-a",
                    "token": "private-token",
                }
            },
        )
