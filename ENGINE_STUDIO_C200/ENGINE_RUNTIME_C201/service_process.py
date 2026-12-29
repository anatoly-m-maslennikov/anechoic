"""Run one admitted Stage 1 service on its supervisor's inherited listener."""

import argparse
import os
import socket

import uvicorn

from ..API_BACKEND_C206.service__shared import create_app as backend_app
from ..MCP_C207.service__shared import BackendProbe
from ..MCP_C207.service__shared import create_app as mcp_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("backend", "mcp"))
    parser.add_argument("fd", type=int)
    args = parser.parse_args()
    launch_id, token = (
        os.environ[key]
        for key in ("ANECHOIC_SERVICE_LAUNCH", "ANECHOIC_SERVICE_HEALTH_TOKEN")
    )
    tool_port = os.environ.get("ANECHOIC_TOOL_PORT", "")
    if (
        not tool_port.isascii()
        or not tool_port.isdecimal()
        or not 0 < int(tool_port) < 65536
    ):
        parser.error("Invalid private tool bridge port")
    if args.service == "backend":
        app = backend_app(launch_id, token, tool_port=int(tool_port))
    else:
        backend = BackendProbe(
            int(os.environ["ANECHOIC_BACKEND_PORT"]),
            os.environ["ANECHOIC_BACKEND_LAUNCH"],
            os.environ["ANECHOIC_BACKEND_HEALTH_TOKEN"],
        )
        app = mcp_app(
            launch_id,
            token,
            backend,
            lifecycle_tools=True,
        )
    config = uvicorn.Config(
        app,
        log_level=os.environ.get("ANECHOIC_LOG_LEVEL", "info").lower(),
        access_log=False,
    )
    with socket.socket(fileno=args.fd) as listener:
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
