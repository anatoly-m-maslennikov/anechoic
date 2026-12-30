"""Exercise the Linux watch protocol, including loss on the actual watched fd."""

import os
import sys
import unittest
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic

from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210._linux_watch import (
    _CREATED,
    _DIRECTORY,
    _EVENT,
    _OVERFLOW,
    _notifications,
)
from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    FileObserver,
    RawFileEvent,
)


def _record(wd, mask, name=b""):
    return _EVENT.pack(wd, mask, 0, len(name)) + name


class LinuxWatchRecords(unittest.TestCase):
    def test_overflow_invalidates_other_records_in_the_same_read(self):
        root = b"/control"
        creation = _record(3, _CREATED, b"AN-S-1.md\0")
        self.assertEqual(
            _notifications(creation, {3: root}, root, recursive=True),
            (("created", root + b"/AN-S-1.md", b"", False),),
        )
        self.assertEqual(
            _notifications(
                creation + _record(-1, _OVERFLOW),
                {3: root},
                root,
                recursive=True,
            ),
            (("overflow", root, b"", True),),
        )

    def test_directory_change_requires_rearming_the_recursive_source(self):
        root = b"/control"
        record = _record(3, _CREATED | _DIRECTORY, b"new\0")
        self.assertEqual(
            _notifications(record, {3: root}, root, recursive=True),
            (("restart", root, b"", True),),
        )
        self.assertEqual(
            _notifications(record, {3: root}, root, recursive=False),
            (("created", root + b"/new", b"", True),),
        )


@unittest.skipUnless(sys.platform == "linux", "uses real Linux inotify")
class LinuxWatchNative(unittest.TestCase):
    def test_kernel_overflow_arrives_at_the_checkpoint_observer(self):
        capacity = int(
            Path("/proc/sys/fs/inotify/max_queued_events").read_text()
        )
        maximum = (
            1_048_576
            if os.environ.get("C210_TEST_LARGE_INOTIFY_QUEUE") == "1"
            else 65_536
        )
        if not 1 <= capacity <= maximum:
            self.skipTest(
                "native fixture bounds the maximum number of filesystem events"
            )
        with TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            entered, release, lost = Event(), Event(), Event()
            events: Queue[RawFileEvent] = Queue()

            def hold_reader(event):
                if event.event_type == "created" and event.src_path.endswith(
                    b"/first.md"
                ):
                    entered.set()
                    release.wait(45)
                if event.event_type == "overflow":
                    lost.set()
                if event.event_type == "overflow" or event.src_path.endswith(
                    b"/sentinel.md"
                ):
                    events.put(event)

            observer = FileObserver()
            try:
                paths = (root / "a.md", root / "b.md")
                for path in paths:
                    path.touch()
                registration = observer.schedule(
                    root, hold_reader, recursive=True, loss_aware=True
                )
                (root / "first.md").touch()
                self.assertTrue(entered.wait(3), "Native watch did not start")
                # Alternating otherwise identical CLOSE_WRITE events prevents kernel coalescing.
                for index in range(capacity + 32):
                    os.close(os.open(paths[index % 2], os.O_WRONLY))
                release.set()
                self.assertTrue(lost.wait(35), "Kernel loss was not surfaced")
                self.assertEqual(events.get(timeout=3).event_type, "overflow")
                observer.unschedule(registration)
                observer.schedule(
                    root, events.put, recursive=True, loss_aware=True
                )
                (root / "sentinel.md").touch()
                deadline = monotonic() + 3
                while True:
                    event = events.get(timeout=max(0, deadline - monotonic()))
                    if event.event_type == "created":
                        self.assertEqual(
                            event.src_path, os.fsencode(root / "sentinel.md")
                        )
                        break
            finally:
                release.set()
                observer.close()


if __name__ == "__main__":
    unittest.main()
