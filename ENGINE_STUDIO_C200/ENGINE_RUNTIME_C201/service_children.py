"""Own C206 and C207 in one container only after C201 settles the Project."""

import json
import os
import secrets
import socket
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import field, replace
from uuid import uuid4

import httpx
from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from .mcp_project_folders import private_mcp_bindings
from .project_tool_http import tool_bridge

_SERVICE_MODULES = {
    "backend": "ENGINE_STUDIO_C200.API_BACKEND_C206._resident_entry",
    "mcp": "ENGINE_STUDIO_C200.MCP_C207._resident_entry",
}


@dataclass(
    frozen=True,
    config=ConfigDict(
        strict=True,
        extra="forbid",
        arbitrary_types_allowed=True,
        hide_input_in_errors=True,
    ),
)
class Child:
    process: subprocess.Popen
    port: int
    launch_id: str
    token: str = field(repr=False)
    project_folders: tuple[str, ...] = ()


def _stop(process):
    if process.poll() is None:
        process.terminate()
    process.wait()


def _launch(owned, service, host, port, level, extra):
    launch_id, token = uuid4().hex, secrets.token_urlsafe(32)
    with socket.socket() as listener:
        listener.bind((host, port))
        listener.listen()
        address = listener.getsockname()[1]
        private = {
            "ANECHOIC_MCP_BINDINGS",
            "ANECHOIC_TOOL_PORT",
            "ANECHOIC_BACKEND_PORT",
            "ANECHOIC_BACKEND_LAUNCH",
            "ANECHOIC_BACKEND_HEALTH_TOKEN",
        }
        env = {
            **{
                key: value
                for key, value in os.environ.items()
                if key not in private
            },
            **extra,
            "ANECHOIC_LOG_LEVEL": level,
            "ANECHOIC_SERVICE_LAUNCH": launch_id,
            "ANECHOIC_SERVICE_HEALTH_TOKEN": token,
        }
        fd = listener.fileno()
        argv = [
            sys.executable,
            "-B",
            "-m",
            _SERVICE_MODULES[service],
            str(fd),
        ]
        process = subprocess.Popen(argv, pass_fds=(fd,), env=env)
    owned.callback(_stop, process)
    return Child(process, address, launch_id, token)


def _await_health(service, child):
    """Wait for one correlated reply on the inherited listening socket."""
    error = f"{service} did not confirm health for its owned launch"
    if child.process.poll() is not None:
        raise RuntimeError(error)
    expected = {"ready": True, "launch_id": child.launch_id}
    headers = {"Authorization": f"Bearer {child.token}"}
    with httpx.Client(trust_env=False, timeout=None) as client:
        try:
            reply = client.get(
                f"http://127.0.0.1:{child.port}/health", headers=headers
            )
            ready = reply.status_code == 200 and reply.json() == expected
        except (httpx.RequestError, ValueError) as failure:
            raise RuntimeError(error) from failure
    if not ready or child.process.poll() is not None:
        raise RuntimeError(error)


@contextmanager
def start_services(
    owner,
    *,
    mcp_host="127.0.0.1",
    mcp_port=0,
    log_level="INFO",
    project_bindings=(),
    project_folders=None,
    tools=None,
):
    """Launch one Backend and then one MCP. Do not retry a refused child."""
    if not tools or not any(
        project is owner for project, _ in project_bindings
    ):
        raise ValueError("Services require the admitted Project tool bindings")
    selections = private_mcp_bindings(project_bindings, project_folders)
    with ExitStack() as owned:
        port = owned.enter_context(tool_bridge(project_bindings, tools=tools))
        routing = {"ANECHOIC_TOOL_PORT": str(port)}
        backend = _launch(owned, "backend", "127.0.0.1", 0, log_level, routing)
        _await_health("Backend", backend)
        mcp = _launch(
            owned,
            "mcp",
            mcp_host,
            mcp_port,
            log_level,
            {
                "ANECHOIC_MCP_BINDINGS": json.dumps(selections),
                "ANECHOIC_BACKEND_PORT": str(backend.port),
                "ANECHOIC_BACKEND_LAUNCH": backend.launch_id,
                "ANECHOIC_BACKEND_HEALTH_TOKEN": backend.token,
            },
        )
        _await_health("MCP", mcp)
        yield backend, replace(mcp, project_folders=tuple(selections))
