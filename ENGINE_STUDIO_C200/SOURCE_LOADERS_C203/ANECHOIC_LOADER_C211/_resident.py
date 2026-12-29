"""Owner-side Stage 1 process lifecycle, behind the private C201 launch handoff."""

import logging
import os
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path
from threading import Event, Lock

from ._loader_endpoints import LoaderEndpoints
from ._loader_socket import LoaderSocketServer
from ._loader_wire import dispatch
from ._registration import AdmittedProject, ProjectRegistrations
from ._types import PipelineReply
from ._watcher import ProjectWatcher, _absolute, _watch_paths

_LOG = logging.getLogger(__name__)


class ResidentLoader:
    """Run once with already-issued C209 objects, not settings or wire claims.

    The private launch adapter must supply the roster and confirm startup to
    the parent via its launch channel. This class does not interpret CLI
    arguments for admission, issue grants, or reconstruct a C209 connection.
    """

    def __init__(
        self,
        watcher_id: str,
        admitted: tuple[AdmittedProject, ...],
    ) -> None:
        self._watcher_id = watcher_id
        self._admitted = admitted
        self._shutdown = Event()
        self._launch_lock = Lock()
        self._started = False

    def request_shutdown(self) -> None:
        """Stop accepting work; the serving owner closes its resources once."""
        self._shutdown.set()

    def run(
        self,
        confirm_started: Callable[[], None],
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        """Confirm the validated owner and listener before dispatching any call.

        Run registration calls and watcher drains in the same owner loop.
        The idle accept timeout wakes the loop for watcher work; it is not a
        call deadline.
        Shutdown is separate from EP39 and does not imply Project settlement.
        """
        with self._launch_lock:
            if self._started:
                raise RuntimeError("C211 process startup is single-use")
            self._started = True
        raw_address = self._validate_startup(environ)
        if self._shutdown.is_set():
            return

        watcher = ProjectWatcher(self._watcher_id)
        try:
            registrations = ProjectRegistrations(
                watcher,
                stopping=self._shutdown.is_set,
            )
            endpoints = LoaderEndpoints(self._admitted, registrations)
            with LoaderSocketServer(
                Path(raw_address),
                partial(dispatch, endpoints),
                accepting=lambda: not self._shutdown.is_set(),
            ) as server:
                server.timeout = 0.1
                if self._shutdown.is_set():
                    return
                confirm_started()
                while not self._shutdown.is_set():
                    server.handle_request()
                    if not self._shutdown.is_set():
                        for stage in registrations.drain():
                            outcome = stage.outcome
                            if (
                                not isinstance(outcome, PipelineReply)
                                or outcome.error is not None
                            ):
                                _LOG.warning(
                                    "C211 continuous staging did not confirm a commit"
                                )
        finally:
            watcher.close()

    def _validate_startup(self, environ: Mapping[str, str] | None) -> str:
        if environ is None:
            environ = os.environ
        raw_address = environ.get("ANECHOIC_C211_SOCKET", "")
        if not _absolute(os.fsencode(raw_address)):
            raise ValueError(
                "ANECHOIC_C211_SOCKET must be an absolute socket path"
            )
        if not self._watcher_id.strip():
            raise ValueError("Missing watcher identity")
        for project in self._admitted:
            project.verify()
            _watch_paths(project.admission, self._watcher_id)
        if len({project.server_instance for project in self._admitted}) > 1:
            raise ValueError("C211 roster must belong to the same C202 server")
        return raw_address
