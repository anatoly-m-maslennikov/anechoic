"""Provide bounded file reads and raw directory observation."""

import errno
import hashlib
import os
import stat
import sys
import time
from collections.abc import Callable
from dataclasses import field
from pathlib import Path
from threading import Lock
from typing import Any, overload

from pydantic import (
    ConfigDict,
    InstanceOf,
    ValidatorFunctionWrapHandler,
    field_validator,
)
from pydantic.dataclasses import dataclass
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.api import ObservedWatch

from .._timeout_settings import DEFAULT_TIMEOUTS
from ._file_adapter_io import (
    LimitReached,
    ReadFailure,
    ReadSuperseded,
    open_regular,
    protected,
)
from ._file_adapter_reader_filesystem import _ReaderFilesystem
from ._file_adapter_temporary_boundary import (
    TemporaryBoundaryError,
    validate_directory_components,
)
from ._linux_watch import LinuxWatch

__all__ = [
    "CEILINGS",
    "FileObserver",
    "RawFileEvent",
    "LimitReached",
    "ReadContext",
    "ReadFailure",
    "ReadSuperseded",
    "observe_fixed_project_database",
    "ProjectDatabaseFileIdentity",
    "open_regular",
    "protected",
    "TemporaryBoundaryError",
    "validate_directory_components",
]


CEILINGS = {
    "max_candidates": 1_000_000,
    "max_file_bytes": 64 * 1024 * 1024,
    "max_total_read_bytes": 1024 * 1024 * 1024,
    "timeout_seconds": int(DEFAULT_TIMEOUTS.io_seconds),
    "max_findings": 100_000,
}


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class RawFileEvent:
    """A backend notification with filesystem-encoded paths, not Project paths.

    An absent backend path is represented by empty bytes.
    """

    event_type: str
    src_path: bytes
    dest_path: bytes
    is_directory: bool
    is_synthetic: bool


class _RawEventHandler(FileSystemEventHandler):
    def __init__(self, emit: Callable[[RawFileEvent], None]) -> None:
        self.emit: Callable[[RawFileEvent], None] | None = emit

    def dispatch(self, event: FileSystemEvent) -> None:
        if (emit := self.emit) is not None:
            emit(
                RawFileEvent(
                    event.event_type,
                    os.fsencode(event.src_path),
                    os.fsencode(event.dest_path),
                    event.is_directory,
                    event.is_synthetic,
                )
            )


class FileObserver:
    """One active watchdog observer, explicitly closed by its owner.

    Serialize lifecycle calls on the owner side. Callbacks run on the observer
    thread: they should enqueue and return, not call lifecycle methods. Event
    order and completeness are those of the native backend.
    """

    def __init__(self) -> None:
        self._observer = Observer()
        self._registrations: dict[
            object, tuple[ObservedWatch, _RawEventHandler]
        ] = {}
        self._linux: dict[object, LinuxWatch] = {}
        self._closed = False
        try:
            self._observer.start()
        except BaseException:
            self._observer.stop()
            if self._observer.is_alive():
                self._observer.join()
            raise

    def schedule(
        self,
        directory: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        emit: Callable[[RawFileEvent], None],
        *,
        recursive: bool,
        loss_aware: bool = False,
    ) -> object:
        """Watch a directory as supplied and return an opaque registration handle.

        On failure, silence the handler: Watchdog can attach it before the
        emitter starts.
        """
        if self._closed:
            raise RuntimeError("File observer is closed")
        if loss_aware and sys.platform == "linux":
            registration = object()
            self._linux[registration] = LinuxWatch(
                os.fsencode(directory),
                lambda kind, src, dst, is_dir: emit(
                    RawFileEvent(kind, src, dst, is_dir, False)
                ),
                recursive=recursive,
            )
            return registration
        path = os.fsdecode(directory)
        handler = _RawEventHandler(emit)
        try:
            if not stat.S_ISDIR(os.stat(path).st_mode):
                raise NotADirectoryError(
                    errno.ENOTDIR, os.strerror(errno.ENOTDIR), path
                )
            watch = self._observer.schedule(handler, path, recursive=recursive)
        except BaseException:
            handler.emit = None
            raise
        registration = object()
        self._registrations[registration] = (watch, handler)
        return registration

    def unschedule(self, registration: object) -> None:
        """Remove one registration; an unknown handle raises KeyError.

        For equal watches, detach only this handler from the shared emitter.
        """
        if (linux := self._linux.pop(registration, None)) is not None:
            linux.close()
            return
        watch, handler = self._registrations[registration]
        if any(
            other_watch == watch and other_handle is not registration
            for other_handle, (other_watch, _) in self._registrations.items()
        ):
            self._observer.remove_handler_for_watch(handler, watch)
        else:
            self._observer.unschedule(watch)
        del self._registrations[registration]

    def close(self) -> None:
        """Stop and join the observer once, even if no watches are left."""
        if self._closed:
            return
        self._closed = True
        for linux in self._linux.values():
            linux.close()
        self._linux.clear()
        self._registrations.clear()
        self._observer.stop()
        self._observer.join()


_STATE_DIRECTORY = ".anechoic_runtime"
_DATABASE_NAME = "project.duckdb"
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class ProjectDatabaseFileIdentity:
    device: int
    inode: int


def observe_fixed_project_database(
    root: Path,
) -> tuple[Path, ProjectDatabaseFileIdentity | None]:
    """Observe the fixed target and its identity in a single lookup."""
    target = root / _STATE_DIRECTORY / _DATABASE_NAME
    if root.anchor != "/" or ".." in root.parts or protected(target):
        raise ReadFailure("Expected an admitted canonical Project root")

    root_fd = (
        os.open(root, _DIR_FLAGS)
        if root == Path("/")
        else open_regular(root, directory=True)
    )
    try:
        try:
            state_fd = os.open(_STATE_DIRECTORY, _DIR_FLAGS, dir_fd=root_fd)
        except FileNotFoundError:
            return target, None
        try:
            info = os.stat(
                _DATABASE_NAME, dir_fd=state_fd, follow_symlinks=False
            )
        except FileNotFoundError:
            return target, None
        finally:
            os.close(state_fd)
    finally:
        os.close(root_fd)

    if not stat.S_ISREG(info.st_mode):
        raise ReadFailure(f"Expected a regular Project database: {target}")
    return target, ProjectDatabaseFileIdentity(info.st_dev, info.st_ino)


def _remember_fingerprint(reader, path, raw):
    reader.fingerprints.setdefault(str(path), hashlib.sha256(raw).hexdigest())
    reader.sizes[str(path)] = len(raw)


@dataclass(config=ConfigDict(strict=True, extra="forbid"))
class ReadContext(_ReaderFilesystem):
    roots: list[str]
    limits: dict[str, int]
    started: float = field(default_factory=time.monotonic)
    bytes_read: int = 0
    fingerprints: dict[str, str] = field(default_factory=dict)
    sizes: dict[str, int] = field(default_factory=dict)
    versions: dict[str, tuple[int, ...]] = field(default_factory=dict)
    metadata_inputs: set[str] = field(default_factory=set)
    inventories: dict[str, tuple[str, ...]] = field(default_factory=dict)
    inventory_prunes: dict[str, Callable[[Path], bool]] = field(
        default_factory=dict, init=False
    )
    shallow_inventories: dict[str, tuple[str, ...]] = field(
        default_factory=dict
    )
    candidates: set[str] = field(default_factory=set)
    _read_budget: InstanceOf[Lock] = field(
        default_factory=Lock, init=False, repr=False, compare=False
    )

    @field_validator(
        "roots",
        "limits",
        "started",
        "fingerprints",
        "sizes",
        "versions",
        "metadata_inputs",
        "inventories",
        "shallow_inventories",
        "candidates",
        mode="wrap",
    )
    def _preserve_state(
        cls, value: Any, validate: ValidatorFunctionWrapHandler
    ) -> Any:
        validate(value)
        return value

    def checkpoint(self) -> None:
        if "timeout_seconds" not in self.limits:
            return
        from .._runtime_settings import runtime_timeout

        budget = runtime_timeout("io")
        local_limit = self.limits["timeout_seconds"]
        if local_limit != CEILINGS["timeout_seconds"] and budget is not None:
            budget = min(budget, local_limit)
        if budget is not None and time.monotonic() - self.started >= budget:
            raise LimitReached("timeout_seconds")

    def _allowed_lexical(self, path: Path) -> Path:
        self.checkpoint()
        normalized = Path(os.path.abspath(path))
        if protected(normalized):
            raise ReadFailure("Protected path.")
        if not any(
            normalized.is_relative_to(Path(root)) for root in self.roots
        ):
            raise ReadFailure("Path is outside allowed_read_roots.")
        return normalized

    def allowed(self, path: Path) -> Path:
        normalized = self._allowed_lexical(path)
        if normalized.resolve() != normalized:
            raise ReadFailure("Symlink paths are not admitted.")
        return normalized

    def _open_input(self, path: Path) -> tuple[Path, int]:
        path = self._allowed_lexical(path)
        try:
            return path, open_regular(path)
        except OSError:
            self.allowed(path)
            raise

    @overload
    def read(
        self,
        path: Path,
        *,
        remember: bool = True,
        directory_fd: int | None = None,
        metadata_guard: bool = False,
        skip_version: None = None,
    ) -> bytes: ...

    @overload
    def read(
        self,
        path: Path,
        *,
        remember: bool = True,
        directory_fd: int | None = None,
        metadata_guard: bool = False,
        skip_version: tuple[int, ...] | None,
    ) -> bytes | None: ...

    def read(
        self,
        path: Path,
        *,
        remember: bool = True,
        directory_fd: int | None = None,
        metadata_guard: bool = False,
        skip_version: tuple[int, ...] | None = None,
    ) -> bytes | None:
        if directory_fd is None:
            path, descriptor = self._open_input(path)
        else:
            self.checkpoint()
            if protected(path) or not any(
                path.is_relative_to(root) for root in self.roots
            ):
                raise ReadFailure(
                    "Path is outside the admitted read boundary."
                )
            descriptor = os.open(
                path.name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=directory_fd,
            )
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ReadFailure("Input is not a regular file.")
            version = self.version(info)
            if remember:
                self.versions[str(path)] = version
            if metadata_guard:
                self.metadata_inputs.add(str(path))
            if skip_version is not None and version == skip_version:
                return None
            raw = self._read_bytes(stream, info.st_size)
            self.checkpoint()
            after = os.fstat(stream.fileno())
            if self.version(after) != version:
                raise ReadSuperseded("Input changed during read.")
        if remember and not metadata_guard:
            _remember_fingerprint(self, path, raw)
        return raw

    def _read_bytes(self, stream, size: int) -> bytes:
        with self._read_budget:
            self.check_size(size)
            self.bytes_read += size
        raw = b""
        try:
            raw = stream.read(size)
            return raw
        finally:
            if len(raw) != size:
                with self._read_budget:
                    self.bytes_read -= size - len(raw)

    @staticmethod
    def version(info: os.stat_result) -> tuple[int, ...]:
        return (
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        )

    def check_size(self, size: int) -> None:
        file_limit = self.limits.get("max_file_bytes")
        if file_limit is not None and size > file_limit:
            raise LimitReached("max_file_bytes")
        total_limit = self.limits.get("max_total_read_bytes")
        if total_limit is not None and self.bytes_read + size > total_limit:
            raise LimitReached("max_total_read_bytes")
