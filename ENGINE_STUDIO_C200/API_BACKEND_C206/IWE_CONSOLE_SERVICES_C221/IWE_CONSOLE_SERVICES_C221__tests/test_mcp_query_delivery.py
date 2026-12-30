import asyncio
import json
import os
import socket
import subprocess
import sys
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

import httpx
import uvicorn
from mcp import types
from mcp.shared.exceptions import MCPError
from mcp_types.version import LATEST_HANDSHAKE_VERSION
from pydantic import BaseModel

from ENGINE_STUDIO_C200.API_BACKEND_C206.IWE_CONSOLE_SERVICES_C221.query_run__shared import (
    QueryPort,
    query_tool,
)
from ENGINE_STUDIO_C200.API_BACKEND_C206.service__shared import create_app
from ENGINE_STUDIO_C200.TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.tool_catalog import (
    tool_catalog,
)

_EXCHANGE = "exchange"
_SQL = "SELECT text, detail FROM example"
_AUTH = "Bearer test-admission"

_LOOPBACK = "127.0.0.1"
_BACKEND_LAUNCH = "launch"
_BACKEND_HEALTH = "health"
_MCP_LAUNCH = "mcp-launch"
_MCP_HEALTH = "mcp-health"
_RESIDENT = "ENGINE_STUDIO_C200.MCP_C207._resident_entry"


def _listener():
    listener = socket.socket()
    try:
        listener.bind((_LOOPBACK, 0))
        listener.listen()
    except OSError:
        listener.close()
        raise
    return listener


def _reap(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


class _ReadData(BaseModel):
    data: dict[str, list]


class McpQueryDeliveryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.project = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.selected = {"root": str(self.project), "instance": "instance"}
        self.params = types.CallToolRequestParams(
            name="query_run", arguments={"sql": _SQL}
        )
        self.runtime = Mock()
        self.private_requests = []

    async def asyncSetUp(self):
        client_factory = httpx.AsyncClient
        self.client = await self.enterAsyncContext(
            client_factory(trust_env=False, timeout=5)
        )
        listener = self.enterContext(_listener())
        self.backend_port = listener.getsockname()[1]
        self.backend_url = f"http://{_LOOPBACK}:{self.backend_port}"
        backend = create_app(_BACKEND_LAUNCH, _BACKEND_HEALTH, tool_port=8000)

        async def observe_backend(scope, receive, send):
            self.private_requests.append((scope["method"], scope["path"]))
            await backend(scope, receive, send)

        server = uvicorn.Server(
            uvicorn.Config(
                observe_backend,
                lifespan="off",
                log_level="critical",
                access_log=False,
            )
        )
        self.enterContext(
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kwargs: client_factory(
                    **kwargs,
                    mounts={
                        "http://127.0.0.1:8000": httpx.MockTransport(
                            self.runtime
                        ),
                    },
                ),
            )
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        self.addAsyncCleanup(self.stop_backend, server, task)

    async def stop_backend(self, server, task):
        server.should_exit = True
        await asyncio.wait_for(task, timeout=5)

    async def open_mcp(self):
        env = {
            **os.environ,
            "ANECHOIC_SERVICE_LAUNCH": _MCP_LAUNCH,
            "ANECHOIC_SERVICE_HEALTH_TOKEN": _MCP_HEALTH,
            "ANECHOIC_BACKEND_PORT": str(self.backend_port),
            "ANECHOIC_BACKEND_LAUNCH": _BACKEND_LAUNCH,
            "ANECHOIC_BACKEND_HEALTH_TOKEN": _BACKEND_HEALTH,
            "ANECHOIC_LOG_LEVEL": "critical",
            "ANECHOIC_MCP_BINDINGS": json.dumps(
                {
                    self.selected["root"]: {
                        **self.selected,
                        "token": _AUTH.removeprefix("Bearer "),
                    },
                }
            ),
        }
        with _listener() as listener:
            base = f"http://{_LOOPBACK}:{listener.getsockname()[1]}"
            fd = listener.fileno()
            process = self.enterContext(
                subprocess.Popen(
                    [sys.executable, "-B", "-m", _RESIDENT, str(fd)],
                    cwd=Path(__file__).resolve().parents[4],
                    env=env,
                    pass_fds=(fd,),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )
            self.addCleanup(_reap, process)
        await self.wait_for_mcp(process, base)
        self.private_requests.clear()
        await self.initialize_mcp(base)

    async def wait_for_mcp(self, process, base):
        deadline = monotonic() + 5
        while process.poll() is None and monotonic() < deadline:
            try:
                ready = await self.client.get(
                    base + "/health",
                    headers={"Authorization": f"Bearer {_MCP_HEALTH}"},
                    timeout=0.2,
                )
            except httpx.TransportError:
                await asyncio.sleep(0.01)
                continue
            self.assertEqual(ready.status_code, 200, ready.text)
            self.assertEqual(
                ready.json(), {"ready": True, "launch_id": _MCP_LAUNCH}
            )
            return
        if process.poll() is not None:
            self.fail(
                f"C207 exited {process.returncode}: {process.communicate()[1]}"
            )
        self.fail("C207 did not confirm health")

    async def initialize_mcp(self, base):
        self.mcp_url = httpx.URL(
            base + "/anechoic/mcp",
            params={
                "project_folder": str(self.project),
                "session_id": "delivery-test",
            },
        )
        self.mcp_headers = {
            "Accept": "application/json, text/event-stream",
            "Authorization": "Bearer public-caller",
        }
        self.mcp_ids = count(1)
        response = await self.client.post(
            self.mcp_url,
            headers=self.mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": next(self.mcp_ids),
                "method": "initialize",
                "params": {
                    "protocolVersion": LATEST_HANDSHAKE_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "delivery-test", "version": "1"},
                },
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["result"]["protocolVersion"],
            LATEST_HANDSHAKE_VERSION,
        )
        self.mcp_headers.update(
            {
                "Mcp-Session-Id": response.headers["mcp-session-id"],
                "MCP-Protocol-Version": LATEST_HANDSHAKE_VERSION,
            }
        )
        initialized = await self.client.post(
            self.mcp_url,
            headers=self.mcp_headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        self.assertEqual(initialized.status_code, 202, initialized.text)

    async def mcp_request(self, method, params=None):
        request_id = next(self.mcp_ids)
        response = await self.client.post(
            self.mcp_url,
            headers=self.mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": params or {},
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        reply = response.json()
        self.assertEqual(reply["id"], request_id)
        if "error" in reply:
            error = types.ErrorData.model_validate(reply["error"])
            raise MCPError(error.code, error.message, error.data)
        return reply["result"]

    async def mcp_call(self, params):
        reply = await self.mcp_request(
            "tools/call", params.model_dump(by_alias=True, exclude_none=True)
        )
        return types.CallToolResult.model_validate(reply)

    async def backend_query(self, selection):
        return await self.client.post(
            self.backend_url + "/",
            params=selection,
            json={
                "name": "query_run",
                "arguments": self.params.arguments,
                "exchange_id": _EXCHANGE,
            },
        )

    def query_reply(self, result, **fields):
        return {
            "exchange_id": _EXCHANGE,
            "result": result,
            "_selected_project": self.selected,
            **fields,
        }

    def assert_private_request(self, method):
        self.assertEqual(self.private_requests, [(method, "/")])
        self.runtime.assert_called_once()
        (request,), _ = self.runtime.call_args
        self.assertEqual(request.method, method)
        self.assertEqual(request.url.path, "/")
        self.assertEqual(request.url.params, httpx.QueryParams(self.selected))
        self.assertEqual(request.headers["authorization"], _AUTH)
        return request

    def assert_forwarded_once(self, name="query_run", arguments=None):
        request = self.assert_private_request("POST")
        body = json.loads(request.content)
        exchange = body["exchange_id"]
        self.assertIsInstance(exchange, str)
        self.assertTrue(exchange)
        self.assertEqual(
            body,
            {
                "name": name,
                "arguments": {"sql": _SQL} if arguments is None else arguments,
                "exchange_id": exchange,
            },
        )
        return exchange

    def reset_invocations(self):
        self.private_requests.clear()
        self.runtime.reset_mock(side_effect=True, return_value=True)

    async def test_large_utf8_matrix_is_full_inline_with_no_files(self):
        rows = [
            ["é漢🧪" * 128 + f"\n{index}", {"tag": [None, index]}]
            for index in range(1200)
        ]
        read = Mock(
            return_value=_ReadData(
                data={"column_names": ["text", "detail"], "rows": rows}
            )
        )
        port = QueryPort(object(), read)
        produced = []

        def runtime_reply(request):
            body = json.loads(request.content)
            status, payload = port.invoke(
                body["exchange_id"], body["arguments"]
            )
            self.assertEqual(status, 200)
            produced.append(payload)
            return httpx.Response(
                status, json={**payload, "_selected_project": self.selected}
            )

        await self.open_mcp()
        self.runtime.side_effect = runtime_reply
        reply = await self.mcp_call(self.params)

        exchange = self.assert_forwarded_once()
        read.assert_called_once_with(exchange, _SQL)
        (payload,) = produced
        self.assertEqual(payload["exchange_id"], exchange)
        result = payload["result"]
        self.assertEqual(result["query_id"], exchange)
        self.assertEqual(result["rows"], rows)
        self.assertEqual(result["row_count"], len(rows))
        self.assertGreater(
            len(json.dumps(result, ensure_ascii=False).encode()), 256 * 1024
        )
        self.assertFalse(reply.is_error)
        self.assertEqual(reply.structured_content, result)
        (text,) = reply.content
        assert isinstance(text, types.TextContent)
        self.assertEqual(json.loads(text.text), result)
        self.assertEqual(list(self.project.iterdir()), [])

    async def test_catalog_keeps_exactly_three_tools_and_inline_query(self):
        await self.open_mcp()
        catalog = [*tool_catalog(), query_tool()]
        self.runtime.return_value = httpx.Response(
            200, json={"tools": catalog}
        )
        payload = await self.mcp_request("tools/list")
        self.assert_private_request("GET")
        self.assertEqual(payload["tools"], catalog)
        reply = types.ListToolsResult.model_validate(payload)
        self.assertEqual(
            {tool.name for tool in reply.tools},
            {
                "atom_lifecycle_create_update_atom",
                "atom_lifecycle_change_atom_status",
                "query_run",
            },
        )
        query = next(tool for tool in reply.tools if tool.name == "query_run")
        self.assertIn(
            "Return the complete matrix inline.", query.description or ""
        )
        self.assertNotIn("CSV", query.description or "")

    async def test_backend_has_no_project_readiness_route(self):
        response = await self.client.get(
            self.backend_url + "/project-readiness",
            params=self.selected,
            headers={"authorization": _AUTH},
        )
        self.assertEqual(response.status_code, 404)
        self.runtime.assert_not_called()

    async def test_partial_catalog_is_terminal(self):
        await self.open_mcp()
        self.runtime.return_value = httpx.Response(
            200, json={"tools": [query_tool()]}
        )
        with self.assertRaisesRegex(
            MCPError, "Studio tool catalog unavailable"
        ) as failure:
            await self.mcp_request("tools/list")
        self.assertEqual(failure.exception.code, types.INTERNAL_ERROR)
        self.assert_private_request("GET")

    async def test_lifecycle_results_relay_once_with_the_same_exchange(self):
        await self.open_mcp()
        exchanges = set()
        result = {"source": {"path": "example.md"}}

        def runtime_reply(request):
            exchange = json.loads(request.content)["exchange_id"]
            return httpx.Response(
                200, json={"exchange_id": exchange, "result": result}
            )

        for tool in tool_catalog():
            with self.subTest(tool=tool["name"]):
                self.reset_invocations()
                params = types.CallToolRequestParams(name=tool["name"])
                self.runtime.side_effect = runtime_reply
                reply = await self.mcp_call(params)
                self.assertFalse(reply.is_error)
                self.assertEqual(reply.structured_content, result)
                exchange = self.assert_forwarded_once(params.name, {})
                self.assertNotIn(exchange, exchanges)
                exchanges.add(exchange)

    async def test_wrong_scope_or_exchange_is_terminal(self):
        result = {"query_id": _EXCHANGE}
        valid = self.query_reply(result)
        variants = (
            (self.selected, {**valid, "_selected_project": None}),
            (
                self.selected,
                self.query_reply(
                    result,
                    _selected_project={**self.selected, "root": "/other"},
                ),
            ),
            (
                self.selected,
                self.query_reply(
                    result,
                    _selected_project={**self.selected, "instance": "foreign"},
                ),
            ),
            (self.selected, self.query_reply(result, exchange_id="foreign")),
            (self.selected, self.query_reply({"query_id": "foreign"})),
            ([*self.selected.items(), ("instance", "instance")], valid),
        )
        for selection, payload in variants:
            with self.subTest(selection=selection, payload=payload):
                self.runtime.reset_mock(return_value=True)
                self.runtime.return_value = httpx.Response(200, json=payload)
                reply = await self.backend_query(selection)
                self.assertEqual(reply.status_code, 422)
                self.assertEqual(
                    reply.json(),
                    {"error": "delivery", "exchange_id": _EXCHANGE},
                )
                self.runtime.assert_called_once()
        self.assertEqual(list(self.project.iterdir()), [])

    async def test_owner_errors_remain_correlated_and_are_not_retried(self):
        await self.open_mcp()
        for status, error in (
            (422, "sql"),
            (422, "delivery"),
            (503, "io"),
            (502, "outcome_unknown"),
        ):
            with self.subTest(error=error):
                self.reset_invocations()
                self.runtime.side_effect = self.owner_error(status, error)
                reply = await self.mcp_call(self.params)
                exchange = self.assert_forwarded_once()
                self.assertTrue(reply.is_error)
                self.assertEqual(
                    reply.structured_content,
                    {
                        "error": error,
                        "exchange_id": exchange,
                        "trace_id": "trace",
                    },
                )
        self.assertEqual(list(self.project.iterdir()), [])

    def owner_error(self, status, error):
        def runtime_reply(request):
            return httpx.Response(
                status,
                json={
                    "error": error,
                    "exchange_id": json.loads(request.content)["exchange_id"],
                    "trace_id": "trace",
                    "_selected_project": self.selected,
                },
            )

        return runtime_reply

    async def test_unrepresentable_upstream_success_is_terminal(self):
        def runtime_reply(request):
            exchange = json.loads(request.content)["exchange_id"]
            payload = self.query_reply(
                {"query_id": exchange, "rows": [["\ud800"]]},
                exchange_id=exchange,
            )
            return httpx.Response(200, content=json.dumps(payload).encode())

        await self.open_mcp()
        self.runtime.side_effect = runtime_reply
        reply = await self.mcp_call(self.params)
        exchange = self.assert_forwarded_once()
        self.assertTrue(reply.is_error)
        self.assertEqual(
            reply.structured_content,
            {"error": "delivery", "exchange_id": exchange},
        )
        self.assertEqual(list(self.project.iterdir()), [])
