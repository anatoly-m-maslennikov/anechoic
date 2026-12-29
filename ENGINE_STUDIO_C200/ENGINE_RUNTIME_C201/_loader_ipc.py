"""C201 transport for one EP38/39 JSON Lines exchange with resident C211."""

import json
import socket
from collections.abc import Mapping
from contextlib import contextmanager, nullcontext, suppress
from pathlib import Path
from threading import Lock


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate C211 reply field")
    return record


class LoaderNotDispatched(RuntimeError):
    """The transport failed before sending any request bytes."""


class LoaderExchangeUnknown(RuntimeError):
    """No complete terminal reply; this call did not prove any effect."""


class LoaderCancellation:
    """Interrupt local waiting only; this does not cancel owner work."""

    def __init__(self):
        self._lock = Lock()
        self._closed = False
        self._client: socket.socket | None = None

    @contextmanager
    def connected(self, client: socket.socket):
        with self._lock:
            if self._closed:
                raise LoaderNotDispatched("C211 exchange closed before send")
            self._client = client
        try:
            yield
        finally:
            with self._lock:
                self._client = None

    def close(self):
        with self._lock:
            self._closed = True
            if self._client is not None:
                with suppress(OSError):
                    self._client.shutdown(socket.SHUT_RDWR)


def exchange(
    address: Path,
    request: Mapping[str, object],
    *,
    cancellation: LoaderCancellation | None = None,
) -> dict[str, object]:
    """Send one encoded request and receive one reply, without resending it.

    The endpoint caller owns the request and reply shapes and their correlation.
    This layer never interprets an acknowledgment as registration or settlement.
    """
    payload = (json.dumps(dict(request), allow_nan=False) + "\n").encode(
        "utf-8"
    )
    try:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    except OSError as error:
        raise LoaderNotDispatched(
            "C211 IPC socket could not be opened"
        ) from error
    with client:
        try:
            client.setblocking(True)
            client.connect(str(address))
        except OSError as error:
            raise LoaderNotDispatched(
                "C211 IPC could not connect before dispatch"
            ) from error
        with cancellation.connected(client) if cancellation else nullcontext():
            try:
                client.sendall(payload)
                with client.makefile("rb") as reply:
                    line = reply.readline()
            except OSError as error:
                raise LoaderExchangeUnknown(
                    "C211 IPC did not return a terminal reply"
                ) from error
    if not line.endswith(b"\n"):
        raise LoaderExchangeUnknown(
            "C211 IPC did not return a complete reply record"
        )
    try:
        message = json.loads(
            line.decode("utf-8"), object_pairs_hook=_unique_fields
        )
    except (UnicodeError, ValueError) as error:
        raise LoaderExchangeUnknown(
            "C211 returned an invalid JSON reply"
        ) from error
    if not isinstance(message, dict):
        raise LoaderExchangeUnknown("C211 terminal reply is not a JSON record")
    return message
