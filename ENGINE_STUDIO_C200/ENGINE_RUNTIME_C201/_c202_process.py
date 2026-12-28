"""Engine-owned native C202 launch and server-scoped readiness."""

import http.client
import json
import os
import socket
import subprocess
import time
from contextlib import contextmanager
from secrets import token_urlsafe


class ServerUnavailable(RuntimeError):
    """The owned C202 exited, failed readiness, or returned the wrong instance."""


class _HealthHTTP(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("private", timeout=None)
        self.path = str(path)

    def connect(self):
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stream.setblocking(True)
        try:
            stream.connect(self.path)
        except OSError:
            stream.close()
            raise
        self.sock = stream


def require_alive(process):
    if process is None or process.poll() is not None:
        raise ServerUnavailable("Owned C202 child exited; no restart")


def await_health(process, socket_path, server_instance, runtime_token):
    """Wait for the C202 listener, then submit exactly one health exchange."""
    connection = _HealthHTTP(socket_path)
    try:
        while True:
            require_alive(process)
            try:
                connection.connect()
            except FileNotFoundError, ConnectionRefusedError:
                time.sleep(0.03)
            else:
                break
        connection.request(
            "POST",
            "/health",
            "{}",
            headers={
                "Content-Type": "application/json",
                "X-Anechoic-Component": "C201",
                "Authorization": "Bearer " + runtime_token,
            },
        )
        response = connection.getresponse()
        body = response.read(4097)
        if len(body) > 4096 or response.status != 200:
            raise ServerUnavailable("C202 health refused or oversized")
        try:
            payload = json.loads(body)
        except (UnicodeError, ValueError) as error:
            raise ServerUnavailable("C202 health reply is not JSON") from error
        if (
            not isinstance(payload, dict)
            or payload.keys() != {"ready", "server_instance"}
            or payload["ready"] is not True
            or payload["server_instance"] != server_instance
        ):
            raise ServerUnavailable(
                "C202 health instance or readiness mismatch"
            )
    except (OSError, http.client.HTTPException) as error:
        raise ServerUnavailable(
            "C202 health exchange did not settle"
        ) from error
    finally:
        connection.close()
    require_alive(process)


def launch(binary, socket_path, grant_file, environment, runtime_token):
    return subprocess.Popen(
        [str(binary), "--c202", str(socket_path), str(grant_file)],
        cwd=socket_path.parent,
        env={**environment, "ANECHOIC_C202_RUNTIME_TOKEN": runtime_token},
    )


def stop(process):
    if process.poll() is None:
        process.terminate()
    process.wait()


class SharedC202:
    """One launch. Project contexts get a readiness check, not process control."""

    def __init__(self, binary, socket_path, grant_file, server_instance):
        self._binary = binary
        self._socket = socket_path
        self._grants = grant_file
        self._instance = server_instance
        self._token = token_urlsafe(32)
        self._process = None
        self._started = False
        self._ready = False

    def require_ready(self):
        if not self._ready:
            raise ServerUnavailable("Shared C202 is not available")
        require_alive(self._process)

    @contextmanager
    def running(self):
        if self._started:
            raise RuntimeError("Shared C202 launch is single-use")
        self._started = True
        process = launch(
            self._binary, self._socket, self._grants, os.environ, self._token
        )
        self._process = process
        try:
            await_health(process, self._socket, self._instance, self._token)
            self._ready = True
            yield self
        finally:
            self._ready = False
            stop(process)
