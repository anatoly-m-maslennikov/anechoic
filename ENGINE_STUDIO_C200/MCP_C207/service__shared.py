"""C207 Streamable HTTP; lifecycle tools require an admitted C218 binding."""

from contextlib import asynccontextmanager

import httpx
from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import MCPError
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from ..API_BACKEND_C206.service__shared import health_authorized
from .decision_tools_http import DecisionToolsHttp


class BackendProbe:
    def __init__(self, port, launch_id, token):
        self.base = f"http://127.0.0.1:{port}"
        self.url = self.base + "/health"
        self.expected = {"ready": True, "launch_id": launch_id}
        self.headers = {"Authorization": f"Bearer {token}"}

    async def ready(self):
        async with httpx.AsyncClient(trust_env=False, timeout=None) as client:  # noqa: S113
            try:
                reply = await client.get(self.url, headers=self.headers)
                return (
                    reply.status_code == 200 and reply.json() == self.expected
                )
            except httpx.RequestError, ValueError:
                return False


class McpEndpoint:
    def __init__(self, sessions):
        self.sessions = sessions

    async def __call__(self, scope, receive, send):
        await self.sessions.handle_request(scope, receive, send)


def create_app(
    launch_id,
    health_token,
    backend,
    *,
    lifecycle_tools=False,
):
    async def ping(_context, _params):
        if not await backend.ready():
            raise MCPError(types.INTERNAL_ERROR, "Backend unavailable")
        return types.EmptyResult()

    async def health(request):
        if not health_authorized(request, health_token):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        ready = await backend.ready()
        return JSONResponse(
            {"ready": ready, "launch_id": launch_id},
            status_code=200 if ready else 503,
        )

    tools = DecisionToolsHttp(backend) if lifecycle_tools else None
    server = Server(
        "ANECHOIC Studio",
        on_ping=ping,
        on_list_tools=tools.list_tools if tools is not None else None,
        on_call_tool=tools.call_tool if tools is not None else None,
    )
    sessions = StreamableHTTPSessionManager(server, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with sessions.run():
            yield

    routes = [
        Route("/health", health, methods=["GET"]),
        Route(
            "/mcp", McpEndpoint(sessions), methods=["GET", "POST", "DELETE"]
        ),
    ]
    return Starlette(routes=routes, lifespan=lifespan)
