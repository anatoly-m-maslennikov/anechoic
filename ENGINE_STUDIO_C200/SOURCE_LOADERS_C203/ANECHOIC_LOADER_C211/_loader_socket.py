"""Resident C211's local Unix socket framing for the declared loader calls."""

import json
import socketserver
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate C211 call field")
    return record


class _LoaderRequest(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        """Dispatch only complete JSON object records while the owner accepts calls.

        A lost reply does not undo dispatch or cause the call to be replayed.
        """
        try:
            line = self.rfile.readline()
        except ConnectionError:
            return
        if not line.endswith(b"\n"):
            return
        try:
            message = json.loads(
                line.decode("utf-8"), object_pairs_hook=_unique_fields
            )
        except UnicodeError, ValueError:
            return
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
            return


class LoaderSocketServer(socketserver.UnixStreamServer):
    """Serve one request and terminal reply per connection, in the C211 owner.

    The dispatcher owns the declared EP38 and EP39 calls.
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
