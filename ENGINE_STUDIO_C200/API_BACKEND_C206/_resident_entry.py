"""Serve the admitted Backend on its supervisor's inherited listener."""

import argparse
import os
import socket

import uvicorn

from .service__shared import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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
    app = create_app(launch_id, token, tool_port=int(tool_port))
    config = uvicorn.Config(
        app,
        log_level=os.environ.get("ANECHOIC_LOG_LEVEL", "info").lower(),
        access_log=False,
    )
    with socket.socket(fileno=args.fd) as listener:
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
