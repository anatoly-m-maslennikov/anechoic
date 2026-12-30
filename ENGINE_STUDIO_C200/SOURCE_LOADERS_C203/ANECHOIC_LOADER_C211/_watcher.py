"""C211-local registration and observation, before loader settlement."""

import os
import posixpath
import stat
from collections import deque
from dataclasses import field
from threading import Lock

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
    loss: str | None = None
    fence: int | None = None


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class _Watch:
    registration: Registration
    directory: bytes
    exact: bytes | None = None
    root_guard: bool = False
    token: object | None = field(default=None, repr=False)

    def covers(self, path: bytes) -> bool:
        return (
            path == self.exact
            if self.exact is not None
            else _within(self.directory, path)
        )


def _require_disjoint(left: WatcherAdmission, right: WatcherAdmission) -> None:
    for path in left.coverage:
        for peer in right.coverage:
            a, b = os.fsencode(path), os.fsencode(peer)
            if _within(a, b) or _within(b, a):
                raise ValueError(
                    "Raw C211 Project watch coverage overlaps another Project"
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

    def __init__(self, watcher_id: str, *, queue_limit: int = 4096) -> None:
        if not watcher_id.strip():
            raise ValueError("Missing watcher identity")
        self._watcher_id = watcher_id
        self._observer = FileObserver()
        self._active: tuple[Registration, ...] = ()
        self._handles: dict[Scope, list[object]] = {}
        self._intake = Lock()
        self._queue_limit = queue_limit
        self._events: deque[
            tuple[_Watch, tuple[Registration, ...], RawFileEvent]
        ] = deque()
        self._queued: dict[Registration, int] = {}
        self._losses: dict[Registration, str] = {}
        self._epoch: dict[Registration, int] = {}
        self._native_handles: dict[tuple[Registration, bool], object] = {}
        self._tokens: dict[tuple[Registration, bool], object] = {}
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

        for peer in self._active:
            if checkpointed or peer.checkpointed:
                _require_disjoint(admission, peer.admission)
        registration = Registration(admission, roots, exact, checkpointed)
        handles: list[object] = []
        self._handles[admission.scope] = handles
        if checkpointed:
            self.rearm(registration)
        else:
            for root in dict.fromkeys(roots):
                handles.append(self._schedule(_Watch(registration, root)))
        if exact is not None:
            handles.append(
                self._schedule(
                    _Watch(registration, posixpath.dirname(exact), exact)
                )
            )
        with self._intake:
            self._active = (*self._active, registration)
            self._epoch[registration] = 0
        return registration

    def _schedule(self, watch: _Watch) -> object:
        def enqueue(event: RawFileEvent) -> None:
            registration = watch.registration
            with self._intake:
                active = self._active
                if registration not in active or (
                    watch.token is not None
                    and self._tokens.get((registration, watch.root_guard))
                    is not watch.token
                ):
                    return
                if (
                    watch.root_guard
                    and watch.exact in (event.src_path, event.dest_path)
                    and event.event_type in ("created", "deleted", "moved")
                ):
                    self._invalidate(registration, "root_changed")
                elif registration.checkpointed and event.event_type in (
                    "overflow",
                    "restart",
                ):
                    self._invalidate(registration, event.event_type)
                elif not watch.root_guard and registration not in self._losses:
                    count = self._queued.get(registration, 0)
                    if (
                        registration.checkpointed
                        and count >= self._queue_limit
                    ):
                        self._invalidate(registration, "queue_overflow")
                        self._invalidate_move_peer(registration, active, event)
                    else:
                        self._events.append((watch, active, event))
                        self._queued[registration] = count + 1
                elif registration in self._losses and not watch.root_guard:
                    self._invalidate_move_peer(registration, active, event)

        return self._observer.schedule(
            watch.directory,
            enqueue,
            recursive=watch.exact is None,
            loss_aware=watch.registration.checkpointed,
        )

    def _invalidate(self, registration, reason):
        if self._losses.get(registration) != "root_changed":
            self._losses[registration] = reason
        self._epoch[registration] += 1

    def _invalidate_move_peer(self, source, active, event):
        if event.event_type == "moved":
            for path in (event.src_path, event.dest_path):
                if (
                    _absolute(path)
                    and (peer := _unique_owner(active, path)) is not None
                    and peer is not source
                    and peer.checkpointed
                ):
                    self._invalidate(peer, "peer_move_lost")

    def fence(self, registration: Registration) -> int:
        with self._intake:
            return self._epoch[registration]

    def _replace_raw_watch(self, registration, root, *, parent):
        key = registration, parent
        handles = self._handles[registration.admission.scope]
        token = object()
        with self._intake:
            self._tokens[key] = token
        if (prior := self._native_handles.pop(key, None)) is not None:
            self._observer.unschedule(prior)
            handles.remove(prior)
        if parent:
            watch = _Watch(
                registration,
                posixpath.dirname(root),
                root,
                root_guard=True,
                token=token,
            )
        else:
            try:
                if not stat.S_ISDIR(os.lstat(root).st_mode):
                    return
            except (FileNotFoundError, NotADirectoryError):
                return
            watch = _Watch(registration, root, token=token)
        handle = self._schedule(watch)
        handles.append(handle)
        self._native_handles[key] = handle

    def rearm(self, registration: Registration) -> None:
        """Re-arm both sources after loss; inventory starts only after reattachment."""
        (root,) = registration.roots
        self._replace_raw_watch(registration, root, parent=True)
        self._replace_raw_watch(registration, root, parent=False)

    def remove(self, registration: Registration) -> None:
        """Fence queued and racing callbacks before detaching any watch."""
        self._require_open()
        if registration not in self._active:
            raise KeyError("Not an active registration of this watcher")
        with self._intake:
            self._active = tuple(
                item for item in self._active if item is not registration
            )
            self._losses.pop(registration, None)
            self._epoch.pop(registration, None)
            for parent in (False, True):
                self._tokens.pop((registration, parent), None)
        for parent in (False, True):
            self._native_handles.pop((registration, parent), None)
        scope = registration.admission.scope
        handles = self._handles[scope]
        while handles:
            self._observer.unschedule(handles[-1])
            handles.pop()
        del self._handles[scope]

    def drain(self, *, coalesce: bool = True) -> tuple[ObservedBatch, ...]:
        self._require_open()
        changes: dict[Registration, list[Change]] = {}
        with self._intake:
            pending, self._events = self._events, deque()
            losses, self._losses = self._losses, {}
            self._queued.clear()
            fences = self._epoch.copy()
        for watch, intake, event in pending:
            if watch.registration in self._active:
                for registration, change in self._route(watch, intake, event):
                    changes.setdefault(registration, []).append(change)
        return tuple(
            ObservedBatch(registration, (), loss, fences[registration])
            for registration, loss in losses.items()
        ) + tuple(
            ObservedBatch(
                registration,
                _retained(batch) if coalesce else tuple(batch),
                fence=fences[registration]
                if registration.checkpointed
                else None,
            )
            for registration, batch in changes.items()
            if registration not in losses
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
            self._events.clear()
            self._native_handles.clear()
            self._tokens.clear()
            self._losses.clear()
            self._queued.clear()
            self._epoch.clear()
