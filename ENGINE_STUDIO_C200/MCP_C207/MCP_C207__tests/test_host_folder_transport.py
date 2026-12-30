"""Run the C207 resident HTTP transport against a loopback Backend double."""

import json
import os
import socket
import subprocess
import sys
import unittest
from collections.abc import Callable
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlencode

import httpx
from mcp_types.version import LATEST_HANDSHAKE_VERSION, LATEST_MODERN_VERSION

_PATH = "/anechoic/mcp"
_A, _B = "/Users/test/Project +é A", "/Users/test/Project B"
_CLIENT = "codex+1 / α"
_HEADERS = {"Accept": "application/json, text/event-stream"}
_HEALTH_HEADERS = {"Authorization": "Bearer health-secret"}
_HEALTH = {"ready": True, "launch_id": "launch"}
_BACKEND_HEALTH = {"ready": True, "launch_id": "backend-launch"}
_BACKEND_HEADERS = {"Authorization": "Bearer backend-health-secret"}
_LOOPBACK = "127.0.0.1"
_RESIDENT = "ENGINE_STUDIO_C200.MCP_C207._resident_entry"
_ARG = {"sql": "SELECT 1"}
_EXPECTED_NAMES = frozenset(
    {
        "query_run",
        "atom_lifecycle_create_update_atom",
        "atom_lifecycle_change_atom_status",
    }
)
_SETTINGS = {
    _A: {"root": "/project", "instance": "runtime-a", "token": "private-a"},
    _B: {"root": "/peer", "instance": "runtime-b", "token": "private-b"},
}


def _url(folder=_A, client_id=_CLIENT):
    return f"{_PATH}?" + urlencode(
        {"project_folder": folder, "session_id": client_id}
    )


def _message(method, params=None):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": params or {},
    }


_INIT = _message(
    "initialize",
    {
        "protocolVersion": LATEST_HANDSHAKE_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "transport-test", "version": "1"},
    },
)
_CALL = _message("tools/call", {"name": "query_run", "arguments": _ARG})


def _reap(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


@contextmanager
def _launch_resident(bindings, backend_port):
    env = {
        **os.environ,
        "ANECHOIC_SERVICE_LAUNCH": _HEALTH["launch_id"],
        "ANECHOIC_SERVICE_HEALTH_TOKEN": _HEALTH_HEADERS[
            "Authorization"
        ].removeprefix("Bearer "),
        "ANECHOIC_BACKEND_PORT": str(backend_port),
        "ANECHOIC_BACKEND_LAUNCH": _BACKEND_HEALTH["launch_id"],
        "ANECHOIC_BACKEND_HEALTH_TOKEN": _BACKEND_HEADERS[
            "Authorization"
        ].removeprefix("Bearer "),
        "ANECHOIC_LOG_LEVEL": "critical",
    }
    if bindings is None:
        env.pop("ANECHOIC_MCP_BINDINGS", None)
    else:
        env["ANECHOIC_MCP_BINDINGS"] = bindings
    with socket.socket() as listener:
        listener.bind((_LOOPBACK, 0))
        listener.listen()
        port = listener.getsockname()[1]
        fd = listener.fileno()
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", _RESIDENT, str(fd)],
            cwd=Path(__file__).resolve().parents[3],
            env=env,
            pass_fds=(fd,),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    with process:
        try:
            yield process, f"http://{_LOOPBACK}:{port}"
        finally:
            _reap(process)


class _BackendServer(ThreadingHTTPServer):
    daemon_threads = False
    dispatch: Callable[[httpx.Request], httpx.Response | None]


class _BackendHandler(BaseHTTPRequestHandler):
    timeout = 5

    def do_GET(self):
        self.respond()

    def do_POST(self):
        self.respond()

    def respond(self):
        request = httpx.Request(
            self.command,
            f"http://{self.headers['Host']}{self.path}",
            headers=list(self.headers.items()),
            content=self.rfile.read(
                int(self.headers.get("Content-Length", 0))
            ),
        )
        assert isinstance(self.server, _BackendServer)
        reply = self.server.dispatch(request)
        if reply is None:
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        self.send_response_only(reply.status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply.content)))
        self.end_headers()
        self.wfile.write(reply.content)


class HostFolderTransportTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.fail_relay = False
        self.stale_exchange = False
        backend = self.enterContext(
            _BackendServer((_LOOPBACK, 0), _BackendHandler)
        )
        backend.dispatch = self.private_backend
        port = backend.server_address[1]
        self.backend_url = f"http://{_LOOPBACK}:{port}"
        thread = Thread(
            target=backend.serve_forever, kwargs={"poll_interval": 0.01}
        )
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(backend.shutdown)
        process, url = self.enterContext(
            _launch_resident(json.dumps(_SETTINGS), port)
        )
        self.client = self.enterContext(
            httpx.Client(
                base_url=url, headers=_HEADERS, timeout=3, trust_env=False
            )
        )
        deadline = monotonic() + 5
        while process.poll() is None and monotonic() < deadline:
            try:
                ready = self.client.get(
                    "/health", headers=_HEALTH_HEADERS, timeout=0.2
                )
            except httpx.TransportError:
                sleep(0.01)
                continue
            self.assertEqual(ready.status_code, 200, ready.text)
            self.assertEqual(ready.json(), _HEALTH)
            return
        if process.poll() is not None:
            self.fail(
                f"C207 exited {process.returncode}: {process.communicate()[1]}"
            )
        self.fail("C207 did not confirm health")

    def private_backend(self, request):
        if request.method == "GET" and request.url.path == "/health":
            if (
                request.headers.get("authorization")
                == _BACKEND_HEADERS["Authorization"]
            ):
                return httpx.Response(200, json=_BACKEND_HEALTH)
            return httpx.Response(401, json={"error": "unauthorized"})
        self.requests.append(request)
        if self.fail_relay:
            return None
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "tools": [
                        {"name": name, "inputSchema": {"type": "object"}}
                        for name in sorted(_EXPECTED_NAMES)
                    ]
                },
            )
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "exchange_id": "stale"
                if self.stale_exchange
                else body["exchange_id"],
                "result": {"data": [[1]]},
            },
        )

    def open_session(self, url):
        response = self.client.post(url, json=_INIT)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["result"]["protocolVersion"],
            LATEST_HANDSHAKE_VERSION,
        )
        headers = {
            "Mcp-Session-Id": response.headers["mcp-session-id"],
            "MCP-Protocol-Version": LATEST_HANDSHAKE_VERSION,
        }
        initialized = self.client.post(
            url,
            headers=headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        self.assertEqual(initialized.status_code, 202, initialized.text)
        return headers

    def assert_relay(self, request, folder):
        binding = _SETTINGS[folder]
        self.assertEqual(
            str(request.url.copy_with(query=None)), self.backend_url + "/"
        )
        self.assertEqual(
            request.url.params.multi_items(),
            [
                ("root", binding["root"]),
                ("instance", binding["instance"]),
            ],
        )
        self.assertEqual(
            request.headers["authorization"], f"Bearer {binding['token']}"
        )
        self.assertNotIn("mcp-session-id", request.headers)

    def test_two_folders_one_client_keep_separate_catalog_and_invocation(
        self,
    ):
        transport_ids = []
        for folder in (_A, _B):
            url = _url(folder)
            transport = self.open_session(url)
            transport_ids.append(transport["Mcp-Session-Id"])
            headers = {**transport, "Authorization": "Bearer untrusted-public"}
            listing = self.client.post(
                url, headers=headers, json=_message("tools/list")
            )
            self.assertEqual(listing.status_code, 200, listing.text)
            self.assertEqual(
                {tool["name"] for tool in listing.json()["result"]["tools"]},
                _EXPECTED_NAMES,
            )
            called = self.client.post(url, headers=headers, json=_CALL)
            self.assertEqual(called.status_code, 200, called.text)
            self.assertEqual(
                called.json()["result"]["structuredContent"], {"data": [[1]]}
            )
            self.assertEqual(
                called.headers["mcp-session-id"], transport_ids[-1]
            )

        self.assertEqual(len(set(transport_ids)), 2)
        self.assertEqual(
            [request.method for request in self.requests], ["GET", "POST"] * 2
        )
        for request, folder in zip(
            self.requests, (_A, _A, _B, _B), strict=True
        ):
            self.assert_relay(request, folder)
        for idx in (1, 3):
            body = json.loads(self.requests[idx].content)
            self.assertEqual(set(body), {"name", "arguments", "exchange_id"})
            self.assertEqual(
                (body["name"], body["arguments"]), ("query_run", _ARG)
            )
            self.assertTrue(body["exchange_id"])

    def test_get_post_delete_cannot_change_either_part_of_the_pair(self):
        """Observe headers and disconnect the matching SDK GET SSE stream."""
        transport = self.open_session(_url())
        for mismatched in (_url(_B), _url(client_id="different")):
            for method in ("GET", "POST", "DELETE"):
                with self.subTest(mismatched=mismatched, method=method):
                    response = self.client.request(
                        method,
                        mismatched,
                        headers=transport,
                        json=_CALL if method == "POST" else None,
                    )
                    self.assertEqual(response.status_code, 404, response.text)
        for method in ("GET", "POST", "DELETE"):
            with self.subTest(method=method):
                missing = self.client.request(
                    method, _url(), json=_CALL if method == "POST" else None
                )
                self.assertEqual(missing.status_code, 400, missing.text)
                self.assertNotIn("mcp-session-id", missing.headers)
                invalid = self.client.request(
                    method,
                    _PATH + "?project_folder=%FF&session_id=client",
                    headers=transport,
                    json=_CALL if method == "POST" else None,
                )
                self.assertEqual(invalid.status_code, 400, invalid.text)
                self.assertNotIn("mcp-session-id", invalid.headers)
        raw_sdk_id = transport["Mcp-Session-Id"].partition(".")[0]
        for method in ("GET", "POST", "DELETE"):
            with self.subTest(unsigned_method=method):
                unsigned = self.client.request(
                    method,
                    _url(),
                    json=_CALL if method == "POST" else None,
                    headers={**transport, "Mcp-Session-Id": raw_sdk_id},
                )
                self.assertEqual(unsigned.status_code, 404, unsigned.text)
        self.assertEqual(self.requests, [])

        with self.client.stream(
            "GET",
            _url(),
            headers={
                **transport,
                "Host": "localhost",
                "Accept": "text/event-stream",
            },
        ) as stream:
            self.assertEqual(stream.status_code, 200)
            self.assertEqual(
                stream.headers["mcp-session-id"], transport["Mcp-Session-Id"]
            )
            self.assertEqual(
                stream.headers["content-type"], "text/event-stream"
            )

        deleted = self.client.delete(_url(), headers=transport)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        expired = self.client.post(_url(), headers=transport, json=_CALL)
        self.assertEqual(expired.status_code, 404, expired.text)
        self.assertEqual(self.requests, [])

    def test_bad_selectors_do_not_open_or_dispatch(self):
        valid_folder = urlencode({"project_folder": _A})
        accepted_but_unknown_paths = ("/project", "/unknown", _A.lower())
        noncanonical_paths = (
            _A + "/",
            "relative",
            "/" + _A,
            "/Users/./test/Project +é A",
            _A + "/..",
        )
        bad_queries = [
            "",
            valid_folder,
            f"{valid_folder}&session_id=",
            f"{valid_folder}&session_id=+",
            "project_folder=%GG&session_id=client",
            "project_folder=%&session_id=client",
            "project_folder=%FF&session_id=client",
            "project_folder=%C0%AF&session_id=client",
            "project_folder=%ED%A0%80&session_id=client",
            "project_folder=%00&session_id=client",
            f"{valid_folder}&session_id=%C3",
            f"{valid_folder}&session_id=%7F",
            f"{valid_folder}&session_id=%C2%85",
            f"{valid_folder}&session_id=%0A",
            f"{valid_folder}&session_id=client&",
            f"{valid_folder}&client_session_id=client",
            f"{valid_folder}&session_id=client&%73ession_id=client",
            f"{valid_folder}&{valid_folder}",
            f"{valid_folder}&session_id=client&root=%2Fproject",
            f"{valid_folder}&session_id=client&instance=runtime-a",
            "root=/project&instance=runtime-a",
            *(
                _url(folder).partition("?")[2]
                for folder in accepted_but_unknown_paths + noncanonical_paths
            ),
        ]
        for query in bad_queries:
            with self.subTest(query=query):
                response = self.client.post(
                    _PATH + "?" + query,
                    json=_INIT,
                    headers={
                        "Authorization": "Bearer private-a",
                        "project_folder": "/project",
                        "session_id": "header",
                    },
                )
                self.assertEqual(response.status_code, 400, response.text)
                self.assertNotIn("mcp-session-id", response.headers)
        self.assertEqual(self.requests, [])

    def test_no_old_route_or_slash_fallback_and_health_is_still_private(
        self,
    ):
        for path in ("/mcp", "/anechoic/mcp/"):
            for method in ("GET", "POST", "DELETE"):
                response = self.client.request(
                    method, _url().replace(_PATH, path)
                )
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("location", response.headers)
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 401)
        health = self.client.get("/health", headers=_HEALTH_HEADERS)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), _HEALTH)
        self.assertEqual(self.requests, [])

    def test_reject_nonlocal_authorities(self):
        for headers, status in (
            ({"Host": "not-local.example"}, 421),
            ({"Host": "localhost:123@not-local.example"}, 421),
            ({"Origin": "https://not-local.example"}, 403),
            ({"Origin": "http://localhost:45678/path"}, 403),
            ({"Origin": "http://127.0.0.1:45678@not-local.example"}, 403),
        ):
            with self.subTest(headers=headers):
                invalid = self.client.post(_url(), headers=headers, json=_INIT)
                self.assertEqual(invalid.status_code, status)
                error = "invalid_host" if status == 421 else "invalid_origin"
                self.assertEqual(invalid.json(), {"error": error})
                self.assertNotIn("mcp-session-id", invalid.headers)
        for host in ("localhost", "localhost:8765", "[::1]", "[::1]:8765"):
            valid = self.client.post(
                _url(),
                headers={"Host": host, "Origin": "http://" + host},
                json=_INIT,
            )
            self.assertEqual(valid.status_code, 200, valid.text)
        self.assertEqual(self.requests, [])

    def test_stateless_mcp_keeps_the_public_selector_per_request(self):
        self.assertEqual(LATEST_MODERN_VERSION, "2026-07-28")
        meta = {
            "io.modelcontextprotocol/protocolVersion": LATEST_MODERN_VERSION,
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        headers = {
            "MCP-Protocol-Version": LATEST_MODERN_VERSION,
            "Mcp-Method": "tools/list",
        }
        body = _message("tools/list", {"_meta": meta})
        for folder in (_A, _B):
            reply = self.client.post(_url(folder), headers=headers, json=body)
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertNotIn("mcp-session-id", reply.headers)
            self.assertEqual(
                {tool["name"] for tool in reply.json()["result"]["tools"]},
                _EXPECTED_NAMES,
            )
            self.assert_relay(self.requests[-1], folder)
        transport = self.open_session(_url())
        for url, request_headers in (
            (_url(), {**transport, **headers}),
            (_PATH, headers),
        ):
            result = self.client.post(url, headers=request_headers, json=body)
            self.assertEqual(result.status_code, 400)
        self.assertEqual(len(self.requests), 2)

    def test_transport_loss_and_mismatched_exchange_are_not_replayed(
        self,
    ):
        transport = self.open_session(_url())
        for mode in ("disconnect", "stale exchange"):
            with self.subTest(mode=mode):
                self.fail_relay = mode == "disconnect"
                self.stale_exchange = mode == "stale exchange"
                before = len(self.requests)
                response = self.client.post(
                    _url(), headers=transport, json=_CALL
                )
                self.assertEqual(response.status_code, 200, response.text)
                reply = response.json()["result"]
                self.assertTrue(reply["isError"])
                self.assertEqual(
                    reply["structuredContent"], {"error": "outcome_unknown"}
                )
                self.assertEqual(len(self.requests), before + 1)
                self.assertEqual(self.requests[-1].method, "POST")
                self.assert_relay(self.requests[-1], _A)


class BindingInputTests(unittest.TestCase):
    def test_reject_missing_malformed_or_nonexact_private_binding_objects(
        self,
    ):
        for raw in (
            None,
            "",
            "{",
            "null",
            "{}",
            "[]",
            '{"/host":{},"/host":{}}',
            '{"/host":{"root":"/first","root":"/last","instance":"a","token":"private"}}',
            json.dumps({"/host": {**_SETTINGS[_A], "port": 99}}),
            json.dumps({"/host/": _SETTINGS[_A]}),
            json.dumps(
                {"/host": {**_SETTINGS[_A], "token": "private\nsecret"}}
            ),
            json.dumps({"/host": {**_SETTINGS[_A], "instance": 1}}),
        ):
            with (
                self.subTest(raw=raw),
                _launch_resident(raw, 0) as (process, _),
            ):
                stdout, stderr = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 2, stderr)
                self.assertEqual(stdout, "")
                self.assertEqual(
                    stderr,
                    f"usage: python -m {_RESIDENT} [-h] fd\n"
                    f"python -m {_RESIDENT}: error: Invalid ANECHOIC_MCP_BINDINGS\n",
                )
