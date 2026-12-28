"""Test the timeout policy's Python syntax checks."""

import ast
import textwrap
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from LAYER_1_TEST_GATES_C96.source_inventory.\
    source_timeouts import _violations  # fmt: skip


class SourceTimeoutTests(unittest.TestCase):
    def test_rejects_literal_defaults_arguments_and_deadlines(self):
        source = """from asyncio import wait_for as await_job
import subprocess
import time

def run(timeout=30):
    subprocess.run(["tool"], timeout=30)
    await_job(job, 3 * 10)
    deadline = time.monotonic() + 1
    worker.join(1)
    limits = {"timeout_seconds": 5}
    parser.add_argument("--build-timeout", default=600)
"""
        findings = [
            value.lineno for value, _ in _violations(ast.parse(source))
        ]
        self.assertEqual(sorted(findings), [5, 6, 7, 8, 9, 10, 11])

    def test_accepts_seed_limits_and_non_timeout_numbers(self):
        source = """from runtime_settings_CS7.runtime_settings_CS7__public import runtime_timeout
subprocess.run(["tool"], timeout=runtime_timeout("work"))
wait = runtime_timeout("request")
await_job(job, timeout=wait)
watcher.changes(timeout=0.1)
worker.join(runtime_timeout("shutdown"))
parser.add_argument("--build-timeout", type=float)
assert count < 30
"""
        self.assertEqual(list(_violations(ast.parse(source))), [])

    def test_resolves_imported_listener_with_inherited_request_handling(self):
        source = """from .listener import OwnerListener as Listener

def serve():
    with Listener(address, dispatch) as server:
        server.timeout = 0.1
        while running():
            server.handle_request()
            drain()
"""
        declaration = textwrap.dedent('''\
            import socketserver as sockets

            class OwnerListener(sockets.UnixStreamServer):
                """Serve on the owner loop."""

                def __init__(self, address, dispatch):
                    self.dispatch = dispatch
                    super().__init__(address, Handler)

                def server_close(self):
                    super().server_close()
            ''')
        with TemporaryDirectory() as directory:
            module = Path(directory).resolve() / "listener.py"
            path = module.with_name("owner.py")
            for extra, expected in (
                ("", []),
                (
                    "    def process_request(self, request, address): pass\n",
                    [5],
                ),
                (
                    "def handler(request): read(timeout=request.server.timeout)\n",
                    [5],
                ),
            ):
                with self.subTest(extra=extra):
                    module.write_text(declaration + extra, encoding="utf-8")
                    self.assertEqual(
                        [
                            node.lineno
                            for node, _ in _violations(
                                ast.parse(source), path=path
                            )
                        ],
                        expected,
                    )

    def test_only_inherited_listener_use_is_cadence(self):
        template = """from socketserver import UnixStreamServer as Stream
class Listener(Stream):
    {body}
def serve():
    with Listener(address, Handler) as server:
        server.timeout = 0.1
        {use}
"""
        for body, use, expected in (
            ("pass", "server.handle_request()", []),
            ("def handle_request(self): pass", "server.handle_request()", [6]),
            (
                "def __enter__(self): return other",
                "server.handle_request()",
                [6],
            ),
            (
                "def __init__(self): self.handle_request = other",
                "server.handle_request()",
                [6],
            ),
            ("pass", "server.serve_forever()", [6]),
            (
                "pass",
                "read(timeout=server.timeout)\n        server.handle_request()",
                [6],
            ),
            ("pass", "consume(server)\n        server.handle_request()", [6]),
            ("pass", "server = other\n        server.handle_request()", [6]),
        ):
            with self.subTest(body=body, use=use):
                source = template.format(body=body, use=use)
                self.assertEqual(
                    [
                        node.lineno
                        for node, _ in _violations(ast.parse(source))
                    ],
                    expected,
                )

    def test_unresolved_lookalike_and_connected_socket_still_report(self):
        source = """from unrelated import UnixStreamServer
class Listener(UnixStreamServer):
    pass
with Listener(address, Handler) as server:
    server.timeout = 0.1
    server.handle_request()
peer, address = listener.accept()
peer.settimeout(0.1)
client.timeout = 0.1
"""
        self.assertEqual(
            sorted(
                (node.lineno, use)
                for node, use in _violations(ast.parse(source))
            ),
            [(5, "timeout"), (8, "peer.settimeout argument"), (9, "timeout")],
        )
