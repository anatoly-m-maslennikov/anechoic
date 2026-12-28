"""Shared native test fixture for observed file changes and staging batches."""

import time
from pathlib import Path

from watchdog.observers.polling import PollingObserver

from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.FEATURE_TOOLS.ADAPTERS_C30.sources.watch.source_watcher__pub import (
    SourceWatcher,
)


class ObservedWatcher(SourceWatcher):
    def __init__(self, project, control):
        super().__init__(
            project,
            control,
            observer_factory=lambda: PollingObserver(timeout=0.05),
        )
        self.settled = False

    def await_move(
        self, source: Path, destination: Path, timeout: float
    ) -> bool:
        """Observe both sides without draining or modifying the real event batch."""
        old = source.relative_to(self._root).as_posix()
        new = destination.relative_to(self._root).as_posix()
        queue = self._changes

        def observed():
            return any(
                event["old_path"] == old for event in queue.queue
            ) and any(event["new_path"] == new for event in queue.queue)

        with queue.not_empty:
            return queue.not_empty.wait_for(observed, timeout)

    def close(self):
        super().close()
        self.settled = True


def await_batch(owner, attempt, generation):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        reply = owner.poll(attempt, generation, timeout=0.15)
        if reply is not None:
            return reply
    raise AssertionError("No admitted watcher batch")
