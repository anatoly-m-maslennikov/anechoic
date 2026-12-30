"""C211-local registration and observation, before loader settlement."""

import os
import posixpath
from dataclasses import field
from queue import Empty, SimpleQueue

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    FileObserver,
    RawFileEvent,
)

from ._types import Change, Scope, WatcherAdmission

_RECORD_CONFIG = ConfigDict(strict=True, extra="forbid")


def _absolute(path: bytes) -> bool:
    return (
        path.startswith(b"/")
        and not path.startswith(b"//")
        and b"\0" not in path
        and posixpath.normpath(path) == path
    )


def _within(root: bytes, path: bytes) -> bool:
    return path == root or path.startswith(root.rstrip(b"/") + b"/")


@dataclass(frozen=True, eq=False, slots=True, config=_RECORD_CONFIG)
class Registration:
    """Identity of one successful owner-local registration, not a wire receipt."""

    admission: WatcherAdmission
    roots: tuple[bytes, ...] = field(repr=False)
    declaration: bytes | None = field(repr=False)
    checkpointed: bool = False

    def covers(self, path: bytes) -> bool:
        return path == self.declaration or any(
            _within(root, path) for root in self.roots
        )

    def carrier(self, path: bytes) -> bool:
        return (
            path == self.declaration
            or posixpath.splitext(path)[1].lower() == b".md"
        )


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class ObservedBatch:
    registration: Registration
    changes: tuple[Change, ...]


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class _Watch:
    registration: Registration
    directory: bytes
    exact: bytes | None = None

    def covers(self, path: bytes) -> bool:
        return (
            path == self.exact
            if self.exact is not None
            else _within(self.directory, path)
        )


def _unique_owner(
    registrations: tuple[Registration, ...], path: bytes
) -> Registration | None:
    matches = [
        registration
        for registration in registrations
        if registration.covers(path)
    ]
    return matches[0] if len(matches) == 1 else None


def _move_effects(
    source: bytes,
    destination: bytes,
    before: Registration | None,
    after: Registration | None,
) -> tuple[tuple[Registration, Change], ...]:
    """Split cross-Project moves so neither batch contains a foreign path."""
    if before is not None and before is after:
        return (
            (
                before,
                Change(
                    "renamed", os.fsdecode(source), os.fsdecode(destination)
                ),
            ),
        )
    sides = []
    if before is not None:
        sides.append((before, Change("removed", os.fsdecode(source))))
    if after is not None:
        sides.append((after, Change("created", os.fsdecode(destination))))
    return tuple(sides)


def _retained(
    changes: list[Change] | tuple[Change, ...],
) -> tuple[Change, ...]:
    """Keep the final effect for each path, preserving unsuperseded moves."""
    touched: set[str] = set()
    retained: list[Change] = []
    for change in reversed(changes):
        old_needed = change.path not in touched
        touched.add(change.path)
        if change.kind != "renamed":
            if old_needed:
                retained.append(change)
            continue
        new = change.to_path
        if new is None:
            raise ValueError("A retained move requires its destination")
        new_needed = new not in touched
        touched.add(new)
        if old_needed and new_needed:
            retained.append(change)
        elif old_needed:
            retained.append(Change("removed", change.path))
        elif new_needed:
            retained.append(Change("created", new))
    return tuple(reversed(retained))


def _watch_paths(
    admission: WatcherAdmission, watcher_id: str
) -> tuple[tuple[bytes, ...], bytes | None]:
    if admission.watcher_id != watcher_id:
        raise ValueError("Admission belongs to another watcher")
    scope = admission.scope
    if any(
        not item.strip()
        for item in (scope.project, scope.runtime, scope.instance_id)
    ):
        raise ValueError("Missing Project/Runtime/instance identity")
    roots = tuple(os.fsencode(root) for root in admission.roots)
    exact = (
        None
        if admission.project_declaration is None
        else os.fsencode(admission.project_declaration)
    )
    if (
        not roots
        or not all(map(_absolute, roots))
        or (exact is not None and (not _absolute(exact) or exact == b"/"))
    ):
        raise ValueError("Expected admitted canonical absolute watch paths")
    return roots, exact


class ProjectWatcher:
    """One C210 observer; lifecycle and drain calls are serialized by its owner.

    Observer callbacks only enqueue raw events with their watch and the immutable
    registration view at intake. Neither the callback nor drain grants coverage.
    """

    def __init__(self, watcher_id: str) -> None:
        if not watcher_id.strip():
            raise ValueError("Missing watcher identity")
        self._watcher_id = watcher_id
        self._observer = FileObserver()
        self._active: tuple[Registration, ...] = ()
        self._handles: dict[Scope, list[object]] = {}
        self._events: SimpleQueue[
            tuple[_Watch, tuple[Registration, ...], RawFileEvent]
        ] = SimpleQueue()
        self._closed = False

    def register(
        self, admission: WatcherAdmission, *, checkpointed: bool = False
    ) -> Registration:
        """Activate the registration only after all watches are scheduled.

        A scheduling failure propagates without undoing confirmed watches or
        activating a partial registration. Close owns observer teardown.
        """
        self._require_open()
        roots, exact = _watch_paths(admission, self._watcher_id)
        if admission.scope in self._handles:
            raise ValueError(
                "Project scope already has a registration or a failed watch operation"
            )

        registration = Registration(admission, roots, exact, checkpointed)
        handles: list[object] = []
        self._handles[admission.scope] = handles
        for root in dict.fromkeys(roots):
            handles.append(self._schedule(_Watch(registration, root)))
        if exact is not None:
            handles.append(
                self._schedule(
                    _Watch(registration, posixpath.dirname(exact), exact)
                )
            )
        self._active = (*self._active, registration)
        return registration

    def _schedule(self, watch: _Watch) -> object:
        def enqueue(event: RawFileEvent) -> None:
            active = self._active
            if watch.registration in active:
                self._events.put((watch, active, event))

        return self._observer.schedule(
            watch.directory, enqueue, recursive=watch.exact is None
        )

    def remove(self, registration: Registration) -> None:
        """Fence queued and racing callbacks before detaching any watch."""
        self._require_open()
        if registration not in self._active:
            raise KeyError("Not an active registration of this watcher")
        self._active = tuple(
            item for item in self._active if item is not registration
        )
        scope = registration.admission.scope
        handles = self._handles[scope]
        while handles:
            self._observer.unschedule(handles[-1])
            handles.pop()
        del self._handles[scope]

    def drain(self, *, coalesce: bool = True) -> tuple[ObservedBatch, ...]:
        self._require_open()
        changes: dict[Registration, list[Change]] = {}
        while True:
            try:
                watch, intake, event = self._events.get_nowait()
            except Empty:
                break
            if watch.registration in self._active:
                for registration, change in self._route(watch, intake, event):
                    changes.setdefault(registration, []).append(change)
        return tuple(
            ObservedBatch(
                registration, _retained(batch) if coalesce else tuple(batch)
            )
            for registration, batch in changes.items()
        )

    def _route(
        self,
        watch: _Watch,
        intake: tuple[Registration, ...],
        event: RawFileEvent,
    ) -> tuple[tuple[Registration, Change], ...]:
        source, destination = event.src_path, event.dest_path
        if event.is_directory:
            if (
                watch.registration.checkpointed
                and event.event_type in ("created", "deleted", "moved")
                and any(
                    _absolute(path) and watch.covers(path)
                    for path in (source, destination)
                )
            ):
                # A folder event is a hint to reconcile, not an asserted file capture.
                return (
                    (
                        watch.registration,
                        Change("changed", os.fsdecode(watch.directory)),
                    ),
                )
            return ()
        if event.event_type not in (
            "created",
            "modified",
            "deleted",
            "moved",
        ):
            return ()
        moved = event.event_type == "moved"
        source_valid = _absolute(source)
        destination_valid = moved and _absolute(destination)
        if not (
            (source_valid and watch.covers(source))
            or (destination_valid and watch.covers(destination))
        ):
            return ()

        def owner(path: bytes, valid: bool) -> Registration | None:
            if not valid:
                return None
            match = _unique_owner(intake, path)
            if (
                match is not None
                and match is _unique_owner(self._active, path)
                and match.carrier(path)
            ):
                return match
            return None

        before = owner(source, source_valid)
        if moved:
            after = owner(destination, destination_valid)
            return _move_effects(source, destination, before, after)
        if before is None:
            return ()
        path = os.fsdecode(source)
        if event.event_type == "created":
            return ((before, Change("created", path)),)
        if event.event_type == "modified":
            return ((before, Change("changed", path)),)
        return ((before, Change("removed", path)),)

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("Project watcher is closed")

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._active = ()
            self._observer.close()
            self._handles.clear()
            self._events = SimpleQueue()
