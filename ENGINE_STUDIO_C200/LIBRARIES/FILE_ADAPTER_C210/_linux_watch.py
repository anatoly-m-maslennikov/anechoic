"""Linux checkpoint watch with an explicit kernel-loss signal.

Raw checkpoint consumers re-inventory after directory topology changes. This
port never scans periodically and never guesses the contents of lost events.
"""

import ctypes
import errno
import os
import select
import struct
from threading import Thread

_EVENT = struct.Struct("=iIII")
_MODIFIED = 0x2 | 0x4 | 0x8  # modify, attrib, close-write
_MOVED_FROM, _MOVED_TO = 0x40, 0x80
_CREATED, _DELETED = 0x100, 0x200
_SELF_LOST = 0x400 | 0x800 | 0x2000 | 0x8000  # delete, move, unmount, ignored
_OVERFLOW, _DIRECTORY = 0x4000, 0x40000000
_MASK = (
    _MODIFIED | _MOVED_FROM | _MOVED_TO | _CREATED | _DELETED | 0x400 | 0x800
)
_ONLY_DIRECTORY, _NO_SYMLINK = 0x01000000, 0x02000000


def _records(buffer):
    offset = 0
    while offset < len(buffer):
        wd, mask, _, size = _EVENT.unpack_from(buffer, offset)
        start = offset + _EVENT.size
        offset = start + size
        if offset > len(buffer):
            raise ValueError("Incomplete inotify record")
        name = buffer[start:offset].partition(b"\0")[0]
        yield wd, mask, name


def _notifications(buffer, directories, root, *, recursive):
    # An overflow invalidates the whole read, including records preceding it.
    records = tuple(_records(buffer))
    if any(mask & _OVERFLOW for _, mask, _ in records):
        return (("overflow", root, b"", True),)
    notifications = []
    for wd, mask, name in records:
        directory = directories.get(wd)
        is_dir = bool(mask & _DIRECTORY)
        if directory is None or mask & _SELF_LOST:
            return (("restart", root, b"", True),)
        path = os.path.join(directory, name) if name else directory
        topology = mask & (_CREATED | _DELETED | _MOVED_FROM | _MOVED_TO)
        if is_dir and recursive and topology:
            # Existing watch descriptors may refer to old paths; rearm once
            # before taking a fresh authoritative inventory.
            return (("restart", root, b"", True),)
        if mask & _MOVED_FROM:
            notifications.append(("moved", path, b"", is_dir))
        elif mask & _MOVED_TO:
            notifications.append(("moved", b"", path, is_dir))
        elif mask & _DELETED:
            notifications.append(("deleted", path, b"", is_dir))
        elif mask & _CREATED:
            notifications.append(("created", path, b"", is_dir))
        elif mask & _MODIFIED:
            notifications.append(("modified", path, b"", is_dir))
    return tuple(notifications)


def _checked(result, path):
    if result < 0:
        error = ctypes.get_errno() or errno.EIO
        raise OSError(error, os.strerror(error), path)
    return result


def _raise(error):
    raise error


class LinuxWatch:
    def __init__(self, root: bytes, emit, *, recursive: bool):
        self._root = root
        self._emit = emit
        self._recursive = recursive
        self._directories: dict[int, bytes] = {}
        libc = ctypes.CDLL(None, use_errno=True)
        init = libc.inotify_init1
        init.argtypes, init.restype = [ctypes.c_int], ctypes.c_int
        add = libc.inotify_add_watch
        add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        add.restype = ctypes.c_int
        self._fd = _checked(init(os.O_NONBLOCK | os.O_CLOEXEC), root)
        try:

            def watch(directory):
                wd = _checked(
                    add(
                        self._fd,
                        directory,
                        _MASK | _ONLY_DIRECTORY | _NO_SYMLINK,
                    ),
                    directory,
                )
                self._directories[wd] = directory

            watch(root)
            if recursive:
                for directory, children, _ in os.walk(root, onerror=_raise):
                    children[:] = [
                        name
                        for name in children
                        if not os.path.islink(os.path.join(directory, name))
                    ]
                    if directory != root:
                        watch(directory)
            self._wake, self._stop = os.pipe()
            try:
                self._thread = Thread(
                    target=self._run, name="c210-inotify", daemon=True
                )
                self._thread.start()
            except BaseException:
                os.close(self._wake)
                os.close(self._stop)
                raise
        except BaseException:
            os.close(self._fd)
            raise

    def _run(self):
        try:
            poller = select.poll()
            poller.register(self._fd, select.POLLIN)
            poller.register(self._wake, select.POLLIN)
            while True:
                ready = dict(poller.poll())
                if self._wake in ready:
                    return
                if ready.get(self._fd, 0) != select.POLLIN:
                    raise OSError("inotify descriptor unavailable")
                try:
                    buffer = os.read(self._fd, 64 * 1024)
                except BlockingIOError:
                    continue
                if not buffer:
                    raise OSError("inotify descriptor closed")
                for event in _notifications(
                    buffer,
                    self._directories,
                    self._root,
                    recursive=self._recursive,
                ):
                    self._emit(*event)
        except (OSError, ValueError, struct.error):
            self._emit("restart", self._root, b"", True)

    def close(self):
        os.write(self._stop, b"x")
        self._thread.join()
        for fd in (self._fd, self._wake, self._stop):
            os.close(fd)
