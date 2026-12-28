"""Exercise the C211 socket in a disposable directory without staging."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_socket import (
    LoaderSocketServer,
)


@pytest.mark.parametrize(
    "method,reply",
    [
        (
            "start_loaders",
            {
                "registration": {"attempt_id": "start-1"},
                "staging": {"error": "first_stage_refused"},
            },
        ),
        (
            "stop_loaders",
            {
                "removal": {
                    "registered_by": "start-1",
                    "invocation_id": "stop-1",
                }
            },
        ),
    ],
)
def test_owner_socket_returns_one_terminal_record(method, reply):
    request = {"method": method, "folder": "/selected/.anechoic"}
    dispatch = Mock(return_value=reply)
    with TemporaryDirectory(dir="/tmp") as temporary:
        path = Path(temporary) / "loader.sock"
        with (
            LoaderSocketServer(path, dispatch) as server,
            ThreadPoolExecutor(1) as thread,
        ):
            server.timeout = 3
            owner = thread.submit(server.handle_request)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(3)
                client.connect(str(path))
                client.sendall((json.dumps(request) + "\n").encode())
                with client.makefile("rb") as response:
                    record = response.readline()
                    assert record.endswith(b"\n")
                    assert json.loads(record) == reply
                    assert response.read(1) == b""
            owner.result(timeout=3)
        assert not path.exists()
    dispatch.assert_called_once_with(request)
