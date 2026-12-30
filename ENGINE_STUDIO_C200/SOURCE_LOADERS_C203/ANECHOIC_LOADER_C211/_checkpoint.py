"""C211's immutable checkpoint values and inventory hashing; no filesystem reads."""

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Literal


@dataclass(frozen=True, slots=True)
class Basis:
    project: str
    control_root: str
    root_identity: str
    prefix: str
    capture_format: int

    def digest(self) -> str:
        return _digest(
            [
                "anechoic-c211-checkpoint-v1",
                self.project,
                self.control_root,
                self.root_identity,
                self.prefix,
                self.capture_format,
            ]
        )


@dataclass(frozen=True, slots=True)
class FileVersion:
    """The adapter, not STG or a watcher event, vouches for this evidence."""

    file_identity: str
    change_token: str
    trusted: bool

    def encode(self) -> str:
        return _json([self.file_identity, self.change_token, self.trusted])


@dataclass(frozen=True, slots=True)
class FileEntry:
    digest: str
    version: FileVersion
    outcome: Literal["staged", "rejected"]

    @classmethod
    def capture(
        cls,
        raw: bytes,
        version: FileVersion,
        outcome: Literal["staged", "rejected"],
    ):
        if outcome not in ("staged", "rejected"):
            raise ValueError("Expected a captured carrier verdict")
        return cls(hashlib.sha256(raw).hexdigest(), version, outcome)


@dataclass(frozen=True, slots=True)
class FolderEntry:
    digest: str


type Entry = FileEntry | FolderEntry


@dataclass(frozen=True, slots=True)
class Snapshot:
    basis: Basis
    generation: int
    entries: Mapping[str, Entry]

    def reuse(
        self, basis: Basis, generation: int, path: str, version: FileVersion
    ) -> FileEntry | None:
        result = self.entries.get(path)
        if (
            self.basis == basis
            and self.generation == generation
            and isinstance(self.entries.get("."), FolderEntry)
            and isinstance(result, FileEntry)
            and result.version == version
            and version.trusted
            and version.file_identity
            and version.change_token
        ):
            return result
        return None


def _json(value) -> str:
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


def _digest(value) -> str:
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _path(path: str) -> PurePosixPath:
    value = PurePosixPath(path)
    if (
        value.is_absolute()
        or str(value) != path
        or ".." in value.parts
        or "\0" in path
    ):
        raise ValueError("Expected a normalized control-relative path")
    try:
        path.encode()
    except UnicodeError as error:
        raise ValueError("Expected a UTF-8 control-relative path") from error
    return value


def _folders(files: set[str], folders: set[str]) -> set[str]:
    result = set(folders)
    for path in [*files, *folders]:
        result.update(map(str, _path(path).parents))
    if result.intersection(files):
        raise ValueError(
            "A checkpoint file cannot also be an ancestor or folder"
        )
    return result


def folder_digest(children: list[tuple[str, str, str]]) -> str:
    listing = _json(sorted(children, key=lambda child: child[0]))
    return hashlib.sha256(
        ("anechoic-c211-folder-v1\n" + listing).encode()
    ).hexdigest()


def inventory(
    basis: Basis,
    generation: int,
    *,
    files: dict[str, FileEntry],
    folders: set[str],
    root_readable: bool,
) -> Snapshot:
    """Build the finished snapshot, including explicitly observed empty folders."""
    if generation < 1:
        raise ValueError("Checkpoint generation must be positive")
    if not root_readable:
        if files or folders:
            raise ValueError(
                "An unreadable root cannot authorize descendant captures"
            )
        return Snapshot(basis, generation, MappingProxyType({}))
    directories = _folders(set(files), folders | {"."})
    children: dict[str, list[tuple[str, str, str]]] = {
        path: [] for path in directories
    }
    entries: dict[str, Entry] = dict(files)
    for path, file in files.items():
        relative = _path(path)
        children[str(relative.parent)].append(
            (relative.name, "file", file.digest)
        )
    for path in sorted(
        directories, key=lambda path: (-len(_path(path).parts), path)
    ):
        digest = folder_digest(children[path])
        entries[path] = FolderEntry(digest)
        if path != ".":
            relative = _path(path)
            children[str(relative.parent)].append(
                (relative.name, "folder", digest)
            )
    return Snapshot(basis, generation, MappingProxyType(entries))


def reconcile_inventory(
    basis: Basis,
    prior: Snapshot | None,
    previous_generation: int | None,
    generation: int,
    versions: Mapping[str, FileVersion],
    folders: set[str],
    read: Callable[[str, FileVersion], FileEntry],
) -> Snapshot:
    """Resolve one complete stable inventory; uncertain versions reread the body."""
    _folders(set(versions), folders | {"."})
    files = {}
    for path, version in sorted(versions.items()):
        old = (
            prior.reuse(basis, previous_generation, path, version)
            if prior is not None and previous_generation is not None
            else None
        )
        entry = read(path, version) if old is None else old
        if entry.version != version:
            raise ValueError(
                "Checkpoint capture was superseded after inventory"
            )
        files[path] = entry
    return inventory(
        basis, generation, files=files, folders=folders, root_readable=True
    )


@dataclass(frozen=True, slots=True)
class Delta:
    basis: Basis
    predecessor: int | None
    previous_root_basis: str | None
    generation: int
    removed: tuple[str, ...]
    upsert: tuple[tuple[str, Entry], ...]
    previous_rows: str | None = None


def diff(prior: Snapshot | None, current: Snapshot) -> Delta:
    """Compute path-local writes; always stamp the root with the new generation."""
    if prior is None:
        old, predecessor, previous_root_basis = {}, None, None
    else:
        if current.generation <= prior.generation:
            raise ValueError("Checkpoint generation did not advance")
        old, predecessor = prior.entries, prior.generation
        previous_root_basis = (
            prior.basis.digest()
            if isinstance(old.get("."), FolderEntry)
            else None
        )
    basis_changed = prior is not None and prior.basis != current.basis
    removed = tuple(sorted(old.keys() - current.entries.keys()))
    upsert = tuple(
        sorted(
            (path, entry)
            for path, entry in current.entries.items()
            if path == "." or basis_changed or old.get(path) != entry
        )
    )
    return Delta(
        current.basis,
        predecessor,
        previous_root_basis,
        current.generation,
        removed,
        upsert,
    )
