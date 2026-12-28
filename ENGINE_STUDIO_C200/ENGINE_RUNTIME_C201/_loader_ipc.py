"""C201 transport for one EP38/39 JSON Lines exchange with resident C211."""

import json
import socket
from collections.abc import Mapping
from pathlib import Path


class LoaderNotDispatched(RuntimeError):
    """The transport failed before sending any request bytes."""


class LoaderExchangeUnknown(RuntimeError):
    """No complete terminal reply; this call did not prove any effect."""


def exchange(
    address: Path, request: Mapping[str, object]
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
            client.connect(str(address))
        except OSError as error:
            raise LoaderNotDispatched(
                "C211 IPC could not connect before dispatch"
            ) from error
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
        message = json.loads(line.decode("utf-8"))
    except (UnicodeError, ValueError) as error:
        raise LoaderExchangeUnknown(
            "C211 returned an invalid JSON reply"
        ) from error
    if not isinstance(message, dict):
        raise LoaderExchangeUnknown("C211 terminal reply is not a JSON record")
    return message
