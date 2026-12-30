"""Keep the local public selector fixed for each SDK transport session."""

import hmac
import re
import secrets

from mcp.server.streamable_http import MCP_SESSION_ID_HEADER
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.inbound import MCP_PROTOCOL_VERSION_HEADER
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .project_selection import BINDING_SCOPE_KEY, public_selection

_LOCAL_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
_LOCAL_ORIGINS = [f"http://{host}" for host in _LOCAL_HOSTS]
_SESSION_HEADER = MCP_SESSION_ID_HEADER.encode("ascii")


def local_transport_security():
    return TransportSecuritySettings(
        allowed_hosts=[*_LOCAL_HOSTS, *(f"{host}:*" for host in _LOCAL_HOSTS)],
        allowed_origins=[
            *_LOCAL_ORIGINS,
            *(f"{url}:*" for url in _LOCAL_ORIGINS),
        ],
    )


def _local_authority(value, allowed):
    if value in allowed:
        return True
    base, _, port = value.rpartition(":")
    return (
        base in allowed
        and re.fullmatch(r"[0-9]{1,5}", port) is not None
        and 0 < int(port) < 65536
    )


def _local_error(headers):
    """Check exact loopback authorities and actual ports before the SDK."""
    host = headers.getlist("host")
    if len(host) != 1 or not _local_authority(host[0], _LOCAL_HOSTS):
        return JSONResponse({"error": "invalid_host"}, status_code=421)
    origin = headers.getlist("origin")
    if origin and (
        len(origin) != 1 or not _local_authority(origin[0], _LOCAL_ORIGINS)
    ):
        return JSONResponse({"error": "invalid_origin"}, status_code=403)
    if len(headers.getlist(MCP_PROTOCOL_VERSION_HEADER)) > 1:
        return JSONResponse(
            {"error": "invalid_protocol_version"}, status_code=400
        )
    return None


class McpEndpoint:
    def __init__(self, sessions, bindings):
        self.sessions = sessions
        self.bindings = dict(bindings)
        self.key = secrets.token_bytes(32)

    def _tag(self, opaque_id, selection):
        """Bind the SDK transport ID to the validated, NUL-free selector."""
        data = b"\0".join(
            (opaque_id, *(value.encode() for value in selection))
        )
        return hmac.digest(self.key, data, "sha256").hex().encode("ascii")

    def _unwrap_id(self, public_id, selection):
        opaque_id, separator, tag = public_id.encode("latin-1").rpartition(
            b"."
        )
        if not separator or not opaque_id or len(tag) != 64:
            return None
        if hmac.compare_digest(tag, self._tag(opaque_id, selection)):
            return opaque_id
        return None

    def _public_response(self, message, selection):
        """Return only a bound public transport ID, and none on an error."""
        if message["type"] != "http.response.start":
            return message
        headers = []
        for name, value in message["headers"]:
            if name == _SESSION_HEADER:
                if message["status"] >= 400:
                    continue
                value += b"." + self._tag(value, selection)
            headers.append((name, value))
        return {**message, "headers": headers}

    async def __call__(self, scope, receive, send):
        headers = Headers(scope=scope)
        error = _local_error(headers)
        if error is not None:
            return await error(scope, receive, send)
        try:
            selection = public_selection(scope["query_string"])
            binding = self.bindings[selection[0]]
        except ValueError, KeyError:
            error = JSONResponse(
                {"error": "invalid_project_target"}, status_code=400
            )
            return await error(scope, receive, send)

        request_headers = scope["headers"]
        ids = headers.getlist(MCP_SESSION_ID_HEADER)
        version = headers.get(MCP_PROTOCOL_VERSION_HEADER)
        stateless = (
            version is not None and version not in HANDSHAKE_PROTOCOL_VERSIONS
        )
        if stateless and ids:
            error = JSONResponse(
                {"error": "unexpected_session_id"}, status_code=400
            )
            return await error(scope, receive, send)
        if ids:
            opaque_id = (
                self._unwrap_id(ids[0], selection) if len(ids) == 1 else None
            )
            if opaque_id is None:
                error = JSONResponse(
                    {"error": "session_not_found"}, status_code=404
                )
                return await error(scope, receive, send)
            request_headers = [
                (name, opaque_id if name == _SESSION_HEADER else value)
                for name, value in request_headers
            ]
        elif not stateless and scope["method"] != "POST":
            error = JSONResponse(
                {"error": "session_id_required"}, status_code=400
            )
            return await error(scope, receive, send)

        async def send_public_id(message):
            await send(self._public_response(message, selection))

        private_scope = {
            **scope,
            "headers": request_headers,
            BINDING_SCOPE_KEY: binding,
        }
        await self.sessions.handle_request(
            private_scope, receive, send_public_id
        )
