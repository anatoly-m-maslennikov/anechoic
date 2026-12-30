"""Serve the admitted MCP service on its supervisor's inherited listener."""

import argparse
import os
import socket

import uvicorn

from .project_selection import load_bindings
from .service__shared import BackendProbe, create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fd", type=int)
    args = parser.parse_args()
    launch_id, token = (
        os.environ[key]
        for key in ("ANECHOIC_SERVICE_LAUNCH", "ANECHOIC_SERVICE_HEALTH_TOKEN")
    )
    try:
        bindings = load_bindings(os.environ.get("ANECHOIC_MCP_BINDINGS", ""))
    except ValueError as error:
        parser.error(str(error))
    backend = BackendProbe(
        int(os.environ["ANECHOIC_BACKEND_PORT"]),
        os.environ["ANECHOIC_BACKEND_LAUNCH"],
        os.environ["ANECHOIC_BACKEND_HEALTH_TOKEN"],
    )
    app = create_app(launch_id, token, backend, bindings=bindings)
    config = uvicorn.Config(
        app,
        log_level=os.environ.get("ANECHOIC_LOG_LEVEL", "info").lower(),
        access_log=False,
    )
    with socket.socket(fileno=args.fd) as listener:
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
