"""C211's production read port over the C210 File Adapter."""

import json
import stat
from dataclasses import dataclass, replace
from pathlib import Path

from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    CEILINGS,
    LimitReached,
    ReadContext,
)

from ._capture import _capture_path, capture_carriers
from ._checkpoint import (
    Basis,
    FileEntry,
    FileVersion,
    Snapshot,
    diff,
    inventory,
)
from ._checkpoint_sql import restore
from ._types import Capture, CapturedChange, RetainedCarrier, StagedAtom


@dataclass(frozen=True, slots=True)
class CheckpointInput:
    """Snapshot and generation issued by the selected STG owner, not an event."""

    basis: Basis
    previous_generation: int | None
    next_generation: int
    prior: Snapshot | None
    trust_file_versions: bool = False
    committed_rows: str | None = None


def _absolute(path):
    result = Path(path)
    if not result.is_absolute() or ".." in result.parts or str(result) != path:
        raise OSError("Expected a canonical absolute path from the watcher")
    return result


def _expected_paths(changes):
    expected = set()
    for change in changes:
        if change.kind in ("removed", "renamed"):
            expected.discard(change.path)
        if change.kind != "removed":
            expected.add(
                change.to_path if change.kind == "renamed" else change.path
            )
    return expected


class FileCapture:
    """Read only the issued roots. Never mint a watcher admission or claim completeness from the request."""

    def __init__(
        self,
        watcher,
        *,
        raw_markdown=False,
        checkpoint: CheckpointInput | None = None,
    ):
        if checkpoint is not None and (
            not raw_markdown
            or watcher.roots != (checkpoint.basis.control_root,)
            or watcher.project_declaration is not None
            or watcher.scope.project != checkpoint.basis.project
        ):
            raise ValueError(
                "Checkpoint capture requires one admitted raw STG root"
            )
        self.watcher = watcher
        self.raw_markdown = raw_markdown
        self.checkpoint = checkpoint

    def _reader(self):
        roots = [_absolute(root) for root in self.watcher.coverage]
        return ReadContext(
            roots=[str(root) for root in roots],
            limits={"timeout_seconds": CEILINGS["timeout_seconds"]},
        )

    def _inventory(self, reader):
        versions = {}
        directories = {} if self.checkpoint is not None else None
        paths = set()
        for root in self.watcher.roots:
            paths.update(
                str(path)
                for path in reader.inventory(
                    _absolute(root), versions=versions, directories=directories
                )
            )
        if (exact := self.watcher.project_declaration) is not None:
            reader.checkpoint()
            info = reader.allowed(_absolute(exact)).lstat()
            if not stat.S_ISREG(info.st_mode):
                raise OSError(
                    "The admitted Project Declaration is not a regular file"
                )
            paths.add(exact)
            versions[exact] = reader.version(info)
        if self.checkpoint is not None:
            prefix = self.checkpoint.basis.prefix
            paths = {
                p
                for p in paths
                if Path(p).name.startswith(prefix) and Path(p).suffix == ".md"
            }
            versions = {
                path: version
                for path, version in versions.items()
                if path in paths
            }
        return paths, versions, directories

    def initial_paths(self):
        """Enumerate a proposed initial batch for the owner of the admitted watcher."""
        try:
            paths, _, _ = self._inventory(self._reader())
        except LimitReached as error:
            raise OSError(
                "ANECHOIC source inventory exceeded its read budget"
            ) from error
        return tuple(sorted(paths))

    def __call__(self, request):
        try:
            return self._capture(request)
        except LimitReached as error:
            raise OSError(
                "ANECHOIC source capture exceeded its read budget"
            ) from error

    def _capture(self, request):
        if (
            request.scope != self.watcher.scope
            or request.watcher_id != self.watcher.watcher_id
        ):
            raise OSError("Capture request is not for the bound watcher")
        reader = self._reader()
        initial_inventory = (
            self._inventory(reader) if request.full_inventory else None
        )
        if initial_inventory is not None:
            paths, observed_versions, _ = initial_inventory
            if paths != _expected_paths(request.changes):
                return Capture(())
        else:
            observed_versions = None

        def read(path):
            canonical = _absolute(path)
            raw = reader.read(canonical)
            if raw is None:
                raise OSError(
                    "The File Adapter did not return the admitted carrier"
                )
            if observed_versions is not None and reader.versions.get(
                path
            ) != observed_versions.get(path):
                raise OSError("ANECHOIC source changed after enumeration")
            return raw

        if self.checkpoint is not None and initial_inventory is not None:
            captured = self._checkpoint_capture(
                request, read, initial_inventory
            )
        else:
            captured = capture_carriers(
                request,
                read,
                raw_markdown=self.raw_markdown,
                enumerated_roots=(
                    self.watcher.coverage
                    if observed_versions is not None
                    else None
                ),
            )
        if (
            initial_inventory is not None
            and self._inventory(reader) != initial_inventory
        ):
            raise OSError("ANECHOIC source inventory changed during capture")
        return captured

    def _checkpoint_capture(self, request, read, observed):
        checkpoint = self.checkpoint
        assert checkpoint is not None
        _, versions, directories = observed
        assert directories is not None
        if len(request.changes) != len(versions) or any(
            change.kind not in ("created", "changed")
            for change in request.changes
        ):
            raise OSError(
                "Checkpoint capture requires one observation per inventory path"
            )
        root = checkpoint.basis.control_root
        root_version = directories.get(root)
        if not root_version:
            raise OSError(
                "Checkpoint control root unavailable during inventory"
            )
        basis = replace(
            checkpoint.basis,
            root_identity=f"{root_version[0]}:{root_version[1]}",
        )
        prior = checkpoint.prior
        if (
            checkpoint.committed_rows is not None
            and checkpoint.previous_generation is not None
        ):
            try:
                rows = json.loads(checkpoint.committed_rows)
                prior = restore(
                    basis,
                    checkpoint.previous_generation,
                    ((*row[:-1], int(row[-1])) for row in rows),
                )
            except (IndexError, TypeError, ValueError) as error:
                raise OSError("Invalid checkpoint read evidence") from error
            checkpoint = replace(checkpoint, prior=prior)
        if prior is not None and (
            prior.generation != checkpoint.previous_generation
            or prior.basis.project != basis.project
            or prior.basis.control_root != root
        ):
            raise OSError(
                "Checkpoint is not bound to the retained STG predecessor"
            )
        entries, changes = {}, []
        for change in request.changes:
            entry, carrier = _capture_checkpoint_file(
                checkpoint, basis, request, change, versions, read
            )
            if entry is not None:
                entries[str(Path(change.path).relative_to(root))] = entry
            changes.append(CapturedChange(change, carrier))
        folders = {str(Path(path).relative_to(root)) for path in directories}
        snapshot = inventory(
            basis,
            checkpoint.next_generation,
            files=entries,
            folders=folders,
            root_readable=True,
        )
        delta = diff(prior, snapshot)
        if prior is None:
            delta = replace(
                delta,
                predecessor=checkpoint.previous_generation,
                previous_rows=checkpoint.committed_rows,
            )
        return Capture(
            tuple(changes),
            self.watcher.coverage,
            checkpoint=delta,
            raw_markdown=True,
        )


def _capture_checkpoint_file(
    checkpoint, basis, request, change, versions, read
):
    path = change.path
    metadata = versions[path]
    key = str(Path(path).relative_to(basis.control_root))
    version = FileVersion(
        f"{metadata[0]}:{metadata[1]}",
        json.dumps(metadata[2:]),
        checkpoint.trust_file_versions,
    )
    if checkpoint.prior is not None:
        cached = checkpoint.prior.reuse(
            basis, checkpoint.prior.generation, key, version
        )
        if cached is not None:
            return cached, RetainedCarrier(
                Path(path).name, path, cached.outcome == "staged"
            )
    body = None

    def remember(path):
        nonlocal body
        body = read(path)
        return body

    carrier = _capture_path(request, remember, path, raw_markdown=True)
    entry = (
        FileEntry.capture(
            body,
            version,
            "staged" if isinstance(carrier, StagedAtom) else "rejected",
        )
        if body is not None
        else None
    )
    return entry, carrier
