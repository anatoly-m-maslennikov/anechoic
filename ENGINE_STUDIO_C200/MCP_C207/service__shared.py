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
from .public_transport import McpEndpoint, local_transport_security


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


def create_app(launch_id, health_token, backend, *, bindings):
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

    tools = DecisionToolsHttp(backend)
    server = Server(
        "ANECHOIC Studio",
        on_ping=ping,
        on_list_tools=tools.list_tools,
        on_call_tool=tools.call_tool,
    )
    sessions = StreamableHTTPSessionManager(
        server,
        json_response=True,
        security_settings=local_transport_security(),
    )

    @asynccontextmanager
    async def lifespan(_app):
        async with sessions.run():
            yield

    routes = [
        Route("/health", health, methods=["GET"]),
        Route(
            "/anechoic/mcp",
            McpEndpoint(sessions, bindings),
            methods=["GET", "POST", "DELETE"],
        ),
    ]
    app = Starlette(routes=routes, lifespan=lifespan)
    app.router.redirect_slashes = False
    return app
