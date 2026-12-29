"""Bind C218's ordinary writer traversal to the checked directory identities."""

import os
from contextlib import contextmanager
from pathlib import Path

from .ATOM_FILE_WRITER.atom_file_writer__shared import (
    AtomFileWriter,
    ProjectWriteDenied,
)
from .filesystem_placement import directory, identity

_SCRATCH = Path(".anechoic_tmp/atom_lifecycle")
_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class WriteScope:
    def __init__(self, root, control):
        self.control, self.scratch = control, root / _SCRATCH

    def check_path(self, path):
        if not path.is_relative_to(self.control) and not path.is_relative_to(
            self.scratch
        ):
            raise ProjectWriteDenied(
                "C218 write is outside the admitted control tree"
            )


class GuardedWriter(AtomFileWriter):
    def __init__(self, root, control, tier_one):
        super().__init__(
            root,
            control,
            tier_one=tier_one,
            write_grant=WriteScope(root, control),
        )
        self.pins: dict[Path, tuple[int, int] | None] = {}

    def directory_pins(self, paths, placement):
        """Refuse to pin placement observed through a changed directory."""
        pins = {
            path: pin for item in placement for path, pin in item.directories
        }
        for path in paths:
            relative = self.effect_path(path)
            for parent in (self.root / relative).parents:
                if not parent.is_relative_to(self.root):
                    break
                if parent not in pins:
                    pins[parent] = _pin(parent)
        root_pin = _pin(self.root)
        if root_pin is None:
            raise FileNotFoundError(self.root)
        pins[self.root] = root_pin
        for path, expected in pins.items():
            if _pin(path) != expected:
                raise ValueError(f"Native placement directory changed: {path}")
        return tuple(sorted(pins.items()))

    def check_effect_directory(self, target):
        relative = self.effect_path(target)
        with self._directory(relative.parent, create=False):
            pass

    @contextmanager
    def _directory(self, relative, *, create=True):
        absolute = self.root / relative
        if self.pins and not absolute.is_relative_to(self.root / _SCRATCH):
            with self._checked_directory(relative, create=create) as fd:
                yield fd
        else:
            with super()._directory(relative, create=create) as fd:
                yield fd

    @contextmanager
    def _checked_directory(self, relative, *, create):
        with directory(self.root) as root:
            if identity(os.fstat(root)) != self.pins[self.root]:
                raise ValueError(
                    "Selected Project directory changed at dispatch"
                )
            descriptor = os.dup(root)
            try:
                path = self.root
                for part in relative.parts:
                    path /= part
                    child = self._child(descriptor, part, path, create=create)
                    os.close(descriptor)
                    descriptor = child
                yield descriptor
            finally:
                os.close(descriptor)

    def _child(self, parent, name, path, *, create):
        if path not in self.pins:
            raise ProjectWriteDenied(
                f"Unplanned C218 effect directory: {path}"
            )
        expected = self.pins[path]
        made = False
        if expected is None and create:
            try:
                os.mkdir(name, dir_fd=parent)
                expected = identity(
                    os.stat(name, dir_fd=parent, follow_symlinks=False)
                )
            except OSError as error:
                raise ValueError(
                    f"Cannot materialize the checked effect directory: {path}"
                ) from error
            made = True
        try:
            child = os.open(name, _FLAGS, dir_fd=parent)
        except OSError as error:
            if (
                isinstance(error, FileNotFoundError)
                and expected is None
                and not create
            ):
                raise
            raise ValueError(
                f"Could not open the selected effect directory: {path}"
            ) from error
        if identity(os.fstat(child)) != expected:
            os.close(child)
            raise ValueError(
                f"Selected effect directory changed at dispatch: {path}"
            )
        if made:
            self.pins[path] = expected
        return child


def _pin(path):
    try:
        with directory(path) as descriptor:
            return identity(os.fstat(descriptor))
    except FileNotFoundError:
        return None
