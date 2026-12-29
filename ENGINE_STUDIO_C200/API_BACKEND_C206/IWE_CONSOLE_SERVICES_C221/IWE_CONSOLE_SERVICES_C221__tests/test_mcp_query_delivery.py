import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

import httpx
from mcp import types
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, ConfigDict

from ENGINE_STUDIO_C200.API_BACKEND_C206.IWE_CONSOLE_SERVICES_C221.query_run__shared import (
    QueryPort,
    query_tool,
)
from ENGINE_STUDIO_C200.API_BACKEND_C206.service__shared import create_app
from ENGINE_STUDIO_C200.MCP_C207.decision_tools_http import DecisionToolsHttp
from ENGINE_STUDIO_C200.TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.tool_catalog import (
    tool_catalog,
)

_EXCHANGE = "exchange"
_SQL = "SELECT text, detail FROM example"
_AUTH = "Bearer test-admission"


class _BackendEndpoint(BaseModel):
    base: str


class _Request(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    url: httpx.URL
    headers: dict[str, str]


class _Context(BaseModel):
    request: _Request


class _ExchangeId(BaseModel):
    hex: str


class _ReadData(BaseModel):
    data: dict[str, list]


class McpQueryDeliveryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.project = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.selected = {"root": str(self.project), "instance": "instance"}
        self.backend = create_app("launch", "health", tool_port=8000)
        self.mcp = DecisionToolsHttp(_BackendEndpoint(base="http://backend"))
        self.context = _Context(
            request=_Request(
                url=httpx.URL("http://mcp/").copy_merge_params(self.selected),
                headers={"authorization": _AUTH},
            )
        )
        self.params = types.CallToolRequestParams(
            name="query_run", arguments={"sql": _SQL}
        )
        self.runtime = Mock()
        self.client = httpx.AsyncClient
        self.enterContext(
            patch.object(httpx, "AsyncClient", side_effect=self.local_client)
        )
        self.enterContext(
            patch(
                "ENGINE_STUDIO_C200.MCP_C207.decision_tools_http.uuid4",
                return_value=_ExchangeId(hex=_EXCHANGE),
            )
        )

    def local_client(self, **kwargs):
        return self.client(
            **kwargs,
            mounts={
                "http://backend": httpx.ASGITransport(app=self.backend),
                "http://127.0.0.1:8000": httpx.MockTransport(self.runtime),
            },
        )

    async def backend_query(self, selection):
        async with self.local_client(trust_env=False) as client:
            return await client.post(
                "http://backend/",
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

    def assert_forwarded_once(self):
        self.runtime.assert_called_once()
        (request,), _ = self.runtime.call_args
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.params, httpx.QueryParams(self.selected))
        self.assertEqual(request.headers["authorization"], _AUTH)
        self.assertEqual(
            json.loads(request.content),
            {
                "name": "query_run",
                "arguments": {"sql": _SQL},
                "exchange_id": _EXCHANGE,
            },
        )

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
        status, payload = QueryPort(object(), read).invoke(
            _EXCHANGE, self.params.arguments
        )
        self.assertEqual(status, 200)
        result = payload["result"]
        self.assertEqual(result["rows"], rows)
        self.assertEqual(result["row_count"], len(rows))
        self.assertGreater(
            len(json.dumps(result, ensure_ascii=False).encode()), 256 * 1024
        )
        self.runtime.return_value = httpx.Response(
            200, json=self.query_reply(result)
        )

        reply = await self.mcp.call_tool(self.context, self.params)

        read.assert_called_once_with(_EXCHANGE, _SQL)
        self.assert_forwarded_once()
        self.assertFalse(reply.is_error)
        self.assertEqual(reply.structured_content, result)
        (text,) = reply.content
        assert isinstance(text, types.TextContent)
        self.assertEqual(json.loads(text.text), result)
        self.assertEqual(list(self.project.iterdir()), [])

    async def test_catalog_keeps_exactly_three_tools_and_inline_query(self):
        self.runtime.return_value = httpx.Response(
            200, json={"tools": [*tool_catalog(), query_tool()]}
        )
        reply = await self.mcp.list_tools(self.context, None)
        self.runtime.assert_called_once()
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
        async with self.local_client(trust_env=False) as client:
            response = await client.get(
                "http://backend/project-readiness",
                params=self.selected,
                headers={"authorization": _AUTH},
            )
        self.assertEqual(response.status_code, 404)
        self.runtime.assert_not_called()

    async def test_partial_catalog_is_terminal(self):
        self.runtime.return_value = httpx.Response(
            200, json={"tools": [query_tool()]}
        )
        with self.assertRaisesRegex(
            MCPError, "Studio tool catalog unavailable"
        ):
            await self.mcp.list_tools(self.context, None)
        self.runtime.assert_called_once()

    async def test_lifecycle_results_relay_once_with_the_same_exchange(self):
        for tool in tool_catalog():
            with self.subTest(tool=tool["name"]):
                self.runtime.reset_mock(return_value=True)
                params = types.CallToolRequestParams(name=tool["name"])
                result = {"source": {"path": "example.md"}}
                self.runtime.return_value = httpx.Response(
                    200, json={"exchange_id": _EXCHANGE, "result": result}
                )
                reply = await self.mcp.call_tool(self.context, params)
                self.assertFalse(reply.is_error)
                self.assertEqual(reply.structured_content, result)
                self.runtime.assert_called_once()
                (request,), _ = self.runtime.call_args
                self.assertEqual(
                    request.url.params, httpx.QueryParams(self.selected)
                )
                self.assertEqual(request.headers["authorization"], _AUTH)
                self.assertEqual(
                    json.loads(request.content),
                    {
                        "name": params.name,
                        "arguments": {},
                        "exchange_id": _EXCHANGE,
                    },
                )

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
        for status, error in (
            (422, "sql"),
            (422, "delivery"),
            (503, "io"),
            (502, "outcome_unknown"),
        ):
            with self.subTest(error=error):
                expected = {
                    "error": error,
                    "exchange_id": _EXCHANGE,
                    "trace_id": "trace",
                }
                self.runtime.reset_mock(return_value=True)
                self.runtime.return_value = httpx.Response(
                    status,
                    json={**expected, "_selected_project": self.selected},
                )
                reply = await self.mcp.call_tool(self.context, self.params)
                self.assert_forwarded_once()
                self.assertTrue(reply.is_error)
                self.assertEqual(reply.structured_content, expected)
        self.assertEqual(list(self.project.iterdir()), [])

    async def test_unrepresentable_upstream_success_is_terminal(self):
        payload = self.query_reply(
            {"query_id": _EXCHANGE, "rows": [["\ud800"]]}
        )
        self.runtime.return_value = httpx.Response(
            200, content=json.dumps(payload).encode()
        )
        reply = await self.mcp.call_tool(self.context, self.params)
        self.assertTrue(reply.is_error)
        self.assertEqual(
            reply.structured_content,
            {"error": "delivery", "exchange_id": _EXCHANGE},
        )
        self.assert_forwarded_once()
        self.assertEqual(list(self.project.iterdir()), [])
