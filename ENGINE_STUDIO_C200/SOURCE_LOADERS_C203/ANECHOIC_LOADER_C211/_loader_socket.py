"""Resident C211's local Unix socket framing for the declared loader calls."""

import json
import socketserver
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast


class _LoaderRequest(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            line = self.rfile.readline()
        except ConnectionError:
            return  # The disconnected peer submitted no complete call.
        if not line.endswith(b"\n"):
            return  # No complete request was received; do not dispatch it.
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeError, ValueError):
            return  # A non-record cannot carry the typed endpoint request.
        if not isinstance(message, dict):
            return
        server = cast("LoaderSocketServer", self.server)
        if not server.accepting():
            return
        reply = server.dispatch(message)
        record = json.dumps(dict(reply), allow_nan=False) + "\n"
        try:
            self.wfile.write(record.encode("utf-8"))
        except ConnectionError:
            return  # The owner has dispatched; never replay a lost reply.


class LoaderSocketServer(socketserver.UnixStreamServer):
    """Serve one request and terminal reply per connection, in the C211 owner.

    The supplied dispatcher owns the admitted EP38/39 request and reply types.
    The socket does not grant Project access or represent any loader effect.
    """

    def __init__(
        self,
        address: Path,
        dispatch: Callable[[dict[str, object]], Mapping[str, object]],
        *,
        accepting: Callable[[], bool] = lambda: True,
    ) -> None:
        self.dispatch = dispatch
        self.accepting = accepting
        self._address = address
        self._bound_path: Path | None = None
        super().__init__(str(address), _LoaderRequest)

    def server_bind(self) -> None:
        super().server_bind()
        self._bound_path = self._address

    def server_close(self) -> None:
        super().server_close()
        if self._bound_path is not None:
            self._bound_path.unlink(missing_ok=True)
            self._bound_path = None
