import os
from pathlib import Path
from queue import Empty, Queue
from time import monotonic
from unittest.mock import Mock

import pytest
from watchdog.events import FileCreatedEvent, FileMovedEvent
from watchdog.observers.api import BaseObserver, EventEmitter

from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210 import file_adapter__shared
from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    FileObserver,
    RawFileEvent,
)


class _IdleEmitter(EventEmitter):
    def run(self) -> None:
        self.stopped_event.wait()


class _ControlledObserver(BaseObserver):
    def run(self) -> None:
        self.stopped_event.wait()

    def deliver(self, event, watch) -> None:
        self.event_queue.put((event, watch))
        self.dispatch_events(self.event_queue)


def test_exact_registration_and_final_close(tmp_path, monkeypatch):
    backend = _ControlledObserver(_IdleEmitter)
    start, stop, join = (
        Mock(wraps=method)
        for method in (backend.start, backend.stop, backend.join)
    )
    monkeypatch.setattr(backend, "start", start)
    monkeypatch.setattr(backend, "stop", stop)
    monkeypatch.setattr(backend, "join", join)
    factory = Mock(return_value=backend)
    monkeypatch.setattr(file_adapter__shared, "Observer", factory)
    first, same, shallow = [], [], []
    observer = FileObserver()
    try:
        handle = observer.schedule(tmp_path, first.append, recursive=True)
        peer = observer.schedule(
            os.fsencode(tmp_path), same.append, recursive=True
        )
        other = observer.schedule(tmp_path, shallow.append, recursive=False)
        watches = {
            emitter.watch.is_recursive: emitter.watch
            for emitter in backend.emitters
        }
        assert len(backend.emitters) == 2
        assert all(
            watch.path == os.fspath(tmp_path) for watch in watches.values()
        )

        move = FileMovedEvent(b"/from-\xff", b"/to-\xfe", is_synthetic=True)
        backend.deliver(move, watches[True])
        backend.deliver(FileCreatedEvent("/direct"), watches[False])
        raw_move = RawFileEvent(
            "moved", b"/from-\xff", b"/to-\xfe", False, True
        )
        assert first == same == [raw_move]
        assert shallow == [
            RawFileEvent("created", b"/direct", b"", False, False)
        ]

        observer.unschedule(handle)
        with pytest.raises(KeyError):
            observer.unschedule(handle)
        assert len(backend.emitters) == 2
        backend.deliver(move, watches[True])
        assert first == [raw_move]
        assert same == [raw_move, raw_move]

        observer.unschedule(peer)
        assert {emitter.watch for emitter in backend.emitters} == {
            watches[False]
        }
        observer.unschedule(other)
        assert not backend.emitters
        assert backend.is_alive()
        stop.assert_not_called()
    finally:
        observer.close()
    observer.close()
    factory.assert_called_once_with()
    start.assert_called_once_with()
    stop.assert_called_once_with()
    join.assert_called_once_with()
    assert not backend.is_alive()
    with pytest.raises(RuntimeError, match="closed"):
        observer.schedule(tmp_path, first.append, recursive=True)


def test_schedule_failure_propagates_without_retry(tmp_path, monkeypatch):
    backend = Mock()
    backend.schedule.side_effect = OSError("emitter failed")
    monkeypatch.setattr(file_adapter__shared, "Observer", lambda: backend)
    emit = Mock()
    observer = FileObserver()
    try:
        missing = tmp_path / "missing"
        with pytest.raises(FileNotFoundError):
            observer.schedule(missing, emit, recursive=False)
        regular = tmp_path / "regular"
        regular.touch()
        with pytest.raises(NotADirectoryError):
            observer.schedule(regular, emit, recursive=False)
        backend.schedule.assert_not_called()
        with pytest.raises(OSError, match="emitter failed"):
            observer.schedule(tmp_path, emit, recursive=False)
        backend.schedule.assert_called_once()
        handler = backend.schedule.call_args.args[0]
        handler.dispatch(FileCreatedEvent("/failed-watch"))
        emit.assert_not_called()
        backend.stop.assert_not_called()
    finally:
        observer.close()


def _await_create(
    events: Queue[RawFileEvent], directory: Path, label: str
) -> None:
    """Probe asynchronous native subscriptions within a fixed test budget."""
    deadline = monotonic() + 5
    index = 0
    prefix = os.fsencode(directory / label)
    while monotonic() < deadline:
        (directory / f"{label}{index}").touch()
        index += 1
        probe_deadline = min(deadline, monotonic() + 0.15)
        while (remaining := probe_deadline - monotonic()) > 0:
            try:
                event = events.get(timeout=remaining)
            except Empty:
                break
            if event.event_type == "created" and event.src_path.startswith(
                prefix
            ):
                return
    pytest.fail(f"No native create event for probes at {prefix!r}")


def test_native_observer_keeps_disposable_peer_after_unschedule(tmp_path):
    recursive_root = tmp_path.resolve() / "recursive"
    nested = recursive_root / "nested"
    nested.mkdir(parents=True)
    shallow_root = tmp_path.resolve() / "shallow"
    shallow_nested = shallow_root / "nested"
    shallow_nested.mkdir(parents=True)
    recursive_events: Queue[RawFileEvent] = Queue()
    shallow_events: Queue[RawFileEvent] = Queue()
    observer = FileObserver()
    try:
        registration = observer.schedule(
            recursive_root, recursive_events.put, recursive=True
        )
        observer.schedule(shallow_root, shallow_events.put, recursive=False)
        _await_create(recursive_events, nested, "recursive-probe-")
        _await_create(shallow_events, shallow_root, "shallow-probe-")
        (shallow_nested / "out-of-scope").touch()
        observer.unschedule(registration)
        removed_file = nested / "after-unschedule"
        removed_file.touch()
        _await_create(shallow_events, shallow_root, "remaining-peer-")
    finally:
        observer.close()
    while not recursive_events.empty():
        assert recursive_events.get_nowait().src_path != os.fsencode(
            removed_file
        )
    while not shallow_events.empty():
        event = shallow_events.get_nowait()
        assert not event.src_path.startswith(
            os.fsencode(shallow_nested) + b"/"
        )
