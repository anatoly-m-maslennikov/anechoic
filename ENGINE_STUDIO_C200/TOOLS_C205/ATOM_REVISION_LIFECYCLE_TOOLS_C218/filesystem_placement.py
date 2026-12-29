"""Owner-local native placement, built from exact C210 reads, not projection."""

import os
import re
import stat
from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from pydantic.dataclasses import dataclass

from ...LIBRARIES.carrier_read__shared import carrier_json_parts
from ...LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    CEILINGS,
    LimitReached,
    ReadContext,
    open_regular,
)
from .ATOM_FILE_READER.atom_file_reader__shared import (
    AtomFileReader,
    CarrierName,
    _ignored,
    _reference,
)
from .ATOM_FILE_READER.carrier_identity import checked_identity
from .ATOM_FILE_WRITER.carrier_placement import carrier_destination
from .decision_requests import require_version
from .declaration_literals import COMPONENT, component_identity, project_layout

_CHILD = re.compile(r"[^/]+_(C[0-9]+)", re.ASCII)
_VIEW = re.compile(r"_[A-Z][A-Z0-9_]*", re.ASCII)
_SUBVIEW = re.compile(r"[A-Z][A-Z0-9_]*", re.ASCII)
_ACTIVE_DECLARATION = re.compile(
    r"^[^@]+-COMPONENT_DECLARATION--.*\.md$", re.IGNORECASE
)


def identity(info):
    return info.st_dev, info.st_ino


@contextmanager
def directory(path):
    descriptor = open_regular(path, directory=True)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def entries(scope, path, checked=None):
    scope.allowed(path)
    with directory(path) as descriptor:
        observed = identity(os.fstat(descriptor))
        if checked is not None and checked != observed:
            raise ValueError(f"Directory changed during inventory: {path}")
        with os.scandir(descriptor) as listing:
            result = {}
            for entry in listing:
                scope.checkpoint()
                if len(result) == scope.limits["max_candidates"]:
                    raise LimitReached("max_candidates")
                result[entry.name] = entry.stat(follow_symlinks=False)
    return observed, result


class ScopedAtomReader(AtomFileReader):
    """Use the native selector on one control tree and one root carrier."""

    def __init__(self, selection):
        super().__init__(
            selection.root, selection.prefix, control_root=selection.control
        )
        if (self.root, self.control_root) != (
            selection.root,
            selection.control,
        ):
            raise ValueError("Expected exact Project/control paths")
        self.declaration = selection.declaration

    def read_bytes(self, path, *, header_only=False):
        path = self.root / path
        if path != self.declaration and not path.is_relative_to(
            self.control_root
        ):
            raise ValueError("Carrier is outside the admitted file scope")
        return super().read_bytes(path, header_only=header_only)

    def _matching_names(self, prefix):
        scope = ReadContext([str(self.control_root)], dict(CEILINGS))
        anchor = self.declaration
        if anchor.name.startswith(prefix) and (
            match := self._file.fullmatch(anchor.name)
        ):
            yield anchor, match
        pending: list[tuple[Path, tuple[int, int] | None]] = [
            (self.control_root, None)
        ]
        count = 0
        while pending:
            path, expected = pending.pop()
            _, observed = entries(scope, path, expected)
            count += len(observed)
            if count > scope.limits["max_candidates"]:
                raise LimitReached("max_candidates")
            for name, info in observed.items():
                child = path / name
                if name.startswith(prefix) and (
                    match := self._file.fullmatch(name)
                ):
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError(
                            f"Related Atom carrier is not a regular file: {child}"
                        )
                    yield child, match
                elif stat.S_ISDIR(info.st_mode) and not _ignored(name):
                    pending.append((child, identity(info)))


@dataclass(frozen=True)
class Declaration:
    path: Path
    raw: bytes
    atom_id: str
    version: int
    component: str
    parent: str
    file_version: tuple[int, ...]


@dataclass(frozen=True)
class OwnerPlacement:
    path: Path
    declarations: tuple[Declaration, ...]
    directories: tuple[tuple[Path, tuple[int, int]], ...]


class NativePlacement:
    def __init__(self, selection, reader):
        self.reader, self.selection = reader, selection
        self.boundary = ReadContext(
            [str(selection.control), str(selection.declaration)],
            dict(CEILINGS),
        )
        self.claims = defaultdict(list)
        self.by_atom = defaultdict(list)
        self.directories = {}
        self.children = {}
        self.resolved = {}
        self.count = 0
        self.root, self.tier_one = self._root()
        self._index(selection.control)

    def _parts(self, path):
        raw = self.boundary.read(path, metadata_guard=True)
        header, sections = carrier_json_parts(raw, path)
        match = self.reader._file.fullmatch(path.name)
        if match is None:
            raise ValueError(f"Not a native declaration filename: {path}")
        version, status = checked_identity(
            header, CarrierName(path, _reference(match))
        )
        return raw, header, sections, require_version(version), status

    def _root(self):
        selected = self.selection
        path = selected.declaration
        raw, header, sections, version, status = self._parts(path)
        if (
            sha256(raw).hexdigest() != selected.manifest_sha256
            or header.get("atom_family") != "SPEC"
            or header.get("container") != {"component": "C00"}
            or header.get("tier") != -1
            or header.get("context", {}).get("template")
            != "project_declaration"
            or status != "active"
        ):
            raise ValueError(
                "Admitted Active Project Declaration changed or is invalid"
            )
        tier_one = project_layout(
            sections, control=selected.control, prefix=selected.prefix
        )
        self._require_path(path, header, selected.control, tier_one)
        return Declaration(
            path,
            raw,
            header["atom_id"],
            version,
            "C00",
            "C00",
            self.boundary.versions[str(path)],
        ), tier_one

    def _observe(self, path, expected=None):
        pin, listing = entries(self.boundary, path, expected)
        self.count += len(listing)
        if self.count > self.boundary.limits["max_candidates"]:
            raise LimitReached("max_candidates")
        self.directories[path] = pin
        return listing

    def _index(self, control):
        pending: list[tuple[Path, tuple[int, int] | None]] = [(control, None)]
        while pending:
            owner, expected = pending.pop()
            listing = self._observe(owner, expected)
            self._declarations(owner, listing)
            for name, info in listing.items():
                path = owner / name
                if match := _CHILD.fullmatch(name):
                    self.children.setdefault((owner, match[1]), []).append(
                        path
                    )
                    if stat.S_ISDIR(info.st_mode):
                        pending.append((path, identity(info)))
                elif name == self.tier_one or _VIEW.fullmatch(name):
                    self._buckets(path, info, nested=name != self.tier_one)

    def _buckets(self, path, info, *, nested):
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(
                f"Native Active SPEC bucket aliases another path: {path}"
            )
        if not stat.S_ISDIR(info.st_mode):
            return
        listing = self._observe(path, identity(info))
        self._declarations(path, listing)
        if nested:
            for name, child in listing.items():
                if _SUBVIEW.fullmatch(name):
                    self._buckets(path / name, child, nested=True)

    def _declarations(self, directory, listing):
        expected = sorted(
            directory / name
            for name in listing
            if _ACTIVE_DECLARATION.fullmatch(name)
        )
        if not expected:
            return
        paths = [
            path
            for path in self.boundary.inventory_shallow(
                directory, remember=False
            )
            if _ACTIVE_DECLARATION.fullmatch(path.name)
        ]
        if paths != expected:
            raise ValueError(f"Declaration inventory changed: {directory}")
        for path in paths:
            self._record(path, self.boundary.version(listing[path.name]))

    def _record(self, path, observed):
        raw, header, sections, version, status = self._parts(path)
        if self.boundary.versions[str(path)] != observed:
            raise ValueError(f"Declaration changed during inventory: {path}")
        if status != "active":
            return
        if (
            header.get("atom_family") != "SPEC"
            or header.get("context", {}).get("template")
            != "component_declaration"
        ):
            raise ValueError(
                f"Active Component declaration disagrees with filename: {path}"
            )
        component, parent = component_identity(sections)
        claim = Declaration(
            path, raw, header["atom_id"], version, component, parent, observed
        )
        self.claims[component].append(claim)
        self.by_atom[claim.atom_id].append(claim)

    def resolve(self, component, trail=()):
        if (
            not isinstance(component, str)
            or not COMPONENT.fullmatch(component)
            or component in trail
        ):
            raise ValueError("Invalid or cyclic Component placement")
        if component in self.resolved:
            return self.resolved[component]
        if component == "C00":
            if self.claims.get(component):
                raise ValueError("Competing Active C00 declaration")
            self._require_unique_atom(self.root)
            owner = self.selection.control
            result = OwnerPlacement(
                owner, (self.root,), ((owner, self.directories[owner]),)
            )
        else:
            result = self._child(component, trail)
        self.resolved[component] = result
        return result

    def _child(self, component, trail):
        claims = self.claims.get(component, ())
        if len(claims) != 1:
            raise ValueError(
                f"Expected one Active declaration for {component}; found {len(claims)}"
            )
        (claim,) = claims
        if (
            len(self.by_atom[claim.atom_id]) != 1
            or claim.atom_id == self.root.atom_id
        ):
            raise ValueError(
                f"Duplicate Active declaration Atom ID {claim.atom_id}"
            )
        self._require_unique_atom(claim)
        parent = self.resolve(claim.parent, (*trail, component))
        header, _ = carrier_json_parts(claim.raw, claim.path)
        if (
            header.get("container") != {"component": claim.parent}
            or type(header.get("tier")) is not int
            or header["tier"] < 0
        ):
            raise ValueError(
                f"Component Identity parent or tier does not match carrier: {claim.path}"
            )
        self._require_path(claim.path, header, parent.path, self.tier_one)
        candidates = self.children.get((parent.path, component), ())
        if len(candidates) != 1 or candidates[0] not in self.directories:
            raise ValueError(
                f"Expected one real direct Component directory for {component}"
            )
        (path,) = candidates
        directories = dict(parent.directories)
        for bucket in (claim.path.parent, *claim.path.parent.parents):
            if bucket == parent.path:
                break
            directories[bucket] = self.directories[bucket]
        directories[path] = self.directories[path]
        return OwnerPlacement(
            path,
            (*parent.declarations, claim),
            tuple(sorted(directories.items())),
        )

    def _require_path(self, path, header, owner, tier_one):
        """Check markers and bucket without replacing the admitted filename slug."""
        _, separator, slug = path.stem.partition("--")
        if not separator or not re.fullmatch(
            r"[a-z0-9]+(?:-[a-z0-9]+)*", slug
        ):
            raise ValueError(f"Invalid native declaration slug: {path}")
        expected = carrier_destination(
            self.selection.root,
            self.selection.control,
            tier_one,
            header,
            slug,
            owner,
            None,
        )
        if path != expected:
            raise ValueError(
                f"Declaration is not at its native carrier path: {path}"
            )

    def _require_unique_atom(self, claim):
        active = [
            name.path
            for name in self.reader.revision_names(claim.atom_id)
            if name.ref.version is None
            and self.reader.read_revision(name).header["state"]["status"]
            == "active"
        ]
        if active != [claim.path]:
            raise ValueError(
                f"Expected one exact Active declaration Atom {claim.atom_id}"
            )

    def used_declarations(self):
        declarations = {
            claim
            for item in self.resolved.values()
            for claim in item.declarations
        }
        return tuple(sorted(declarations, key=lambda item: item.path))
