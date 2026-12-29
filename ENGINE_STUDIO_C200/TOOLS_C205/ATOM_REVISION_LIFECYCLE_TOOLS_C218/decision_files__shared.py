"""C218's in-process Canonical-only lifecycle adapter."""

from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from pydantic.dataclasses import dataclass

from ...LIBRARIES.carrier_read__shared import parse_carrier
from .ATOM_FILE_READER.atom_file_reader__shared import summary_line
from .ATOM_FILE_READER.carrier_identity import checked_identity
from .ATOM_FILE_WRITER.atom_file_writer__shared import FileChange
from .CHANGE_ATOM_STATUS.change_atom_status__shared import _plan as plan_status
from .CHANGE_ATOM_STATUS.effects import Effect
from .CHANGE_ATOM_STATUS.replacement import Revisions
from .CHANGE_ATOM_STATUS.status_policy import check_transition
from .CREATE_UPDATE_ATOM.create_update_atom__shared import (
    _draft_body,
    _draft_fields,
    _identify,
    _verify,
)
from .CREATE_UPDATE_ATOM.edit_draft import companion_moves, prepare_edit
from .decision_basis import DecisionBasis
from .decision_requests import (
    CreateDraft,
    DeriveDraft,
    EditDraft,
    StatusChange,
    parse_request,
    require_version,
)
from .filesystem_placement import (
    Declaration,
    NativePlacement,
    ScopedAtomReader,
)
from .guarded_writer import GuardedWriter


def bind_canonical_tools(selection, owner, image) -> "DecisionFiles":
    """Bind the selected host owner and shipped Model without opening a DB port."""
    return DecisionFiles(selection, owner, image)


@dataclass(frozen=True)
class _Draft:
    path: Path
    header: dict
    body: str
    ref: str
    create: bool


@dataclass(frozen=True)
class _Status:
    effect: Effect
    expected_ref: str
    transition: dict


@dataclass(frozen=True)
class _Plan:
    tier_one: str
    declarations: tuple[Declaration, ...]
    owners: tuple
    population: tuple
    directories: tuple
    changes: tuple[FileChange, ...]
    candidates: tuple
    draft: _Draft | None
    status: _Status | None


class DecisionFiles:
    def __init__(self, selection, owner, image):
        self._owner, self._selected = owner, selection
        self._verify_scope()
        self._reader = ScopedAtomReader(selection)
        self._model = DecisionBasis(image)

    @property
    def owner(self):
        return self._owner

    def _verify_scope(self):
        selection, admitted = self._selected, self._owner.admission
        if (
            (selection.root, selection.control, selection.declaration)
            != (
                admitted.project_root,
                admitted.control_root,
                admitted.project_declaration,
            )
            or not selection.root.is_absolute()
            or ".." in selection.root.parts
            or selection.root == Path("/")
            or selection.control.parent != selection.root
            or selection.declaration.parent != selection.root
            or selection.identity != "C00"
        ):
            raise ValueError(
                "C218 requires the exact admitted Project/control/declaration"
            )

    def invoke(self, tool, arguments):
        request = parse_request(tool, arguments)
        marker = datetime.now(UTC).isoformat(timespec="seconds")
        self._verify_scope()
        model = self._model.verify()
        planned = self._plan(request, marker)
        writer = GuardedWriter(
            self._reader.root, self._reader.control_root, planned.tier_one
        )
        with writer.guard(
            lambda: self._check_paths(writer, planned),
            recover_interrupted=False,
        ):
            self._model.validate(
                planned.declarations,
                planned.candidates,
                planned.status.transition
                if planned.status is not None
                else None,
                model,
            )
            self._verify_scope()
            if (
                self._model.verify() != model
                or self._plan(request, marker) != planned
            ):
                raise ValueError(
                    "C218 Model, placement, or planned file inputs changed before dispatch"
                )
            writer.pins = dict(planned.directories)
            self._check_paths(writer, planned)
            return self._dispatch(writer, planned)

    def _plan(self, request, marker):
        """Require the exact admitted root without a rival declaration, even for C00."""
        reader = self._reader
        placement = NativePlacement(self._selected, reader)
        writer = GuardedWriter(
            reader.root, reader.control_root, placement.tier_one
        )
        planning = _Planning(reader, writer, placement)
        placement.resolve("C00")
        if isinstance(request, StatusChange):
            draft, status = None, planning.status(request)
        else:
            draft, status = planning.draft(request, marker), None
        declarations = placement.used_declarations()
        owners = tuple(sorted(placement.resolved.items()))
        paths = {*planning.sources}
        for change in planning.changes:
            paths.update((change.source, change.destination))
        if draft is not None:
            paths.add(draft.path)
        plan = _Plan(
            placement.tier_one,
            declarations,
            owners,
            tuple(sorted(planning.population.items())),
            writer.directory_pins(paths, placement.resolved.values()),
            tuple(planning.changes),
            tuple(planning.candidates),
            draft,
            status,
        )
        self._check_paths(writer, plan)
        return plan

    def _check_paths(self, writer, plan):
        originals = {writer.effect_path(item.source) for item in plan.changes}
        targets = {
            writer.effect_path(item.destination) for item in plan.changes
        }
        if len(originals) != len(plan.changes) or len(targets) != len(
            plan.changes
        ):
            raise ValueError("C218 file effects overlap")
        if plan.draft is not None and plan.draft.create:
            targets.add(writer.effect_path(plan.draft.path))
        if any(writer.occupied(path) for path in targets - originals):
            raise ValueError("A planned C218 destination is occupied")

    def _dispatch(self, writer, plan):
        draft = plan.draft
        if draft is not None and draft.create:
            writer.create(draft.path, draft.header, draft.body)
            try:
                return self._draft_reply(writer, draft)
            except (OSError, ValueError) as error:
                raise RuntimeError(
                    "C218 create could not confirm its file effect"
                ) from error
        try:
            with (
                writer.changes(plan.changes) if plan.changes else nullcontext()
            ):
                return self._verify_moves(writer, plan)
        except (ValueError, OSError) as error:
            raise RuntimeError(
                "C218 could not confirm the file transaction"
            ) from error

    def _verify_moves(self, writer, plan):
        draft = plan.draft
        targets = {item.destination for item in plan.changes}
        for item in plan.changes:
            if item.source not in targets and writer.occupied(item.source):
                raise RuntimeError(
                    f"C218 source still exists after its planned move: {item.source}"
                )
            writer.check_effect_directory(item.destination)
            path, raw = self._reader.read_bytes(item.destination)
            if path != item.destination or sha256(
                raw
            ).hexdigest() != _after_digest(writer, item):
                raise RuntimeError(
                    f"C218 readback differs from the planned carrier or companion: {path}"
                )
        if draft is not None:
            return self._draft_reply(writer, draft, edited=bool(plan.changes))
        assert plan.status is not None
        effect = plan.status.effect
        saved = effect.verify(self._reader)
        if (
            saved["ref_id"] != plan.status.expected_ref
            or saved["path"]
            != effect.destination.relative_to(writer.root).as_posix()
        ):
            raise RuntimeError(
                "C218 status readback differs from the planned revision"
            )
        return {"ref_id": f"{saved['atom_id']}@{saved['version']}"}

    def _draft_reply(self, writer, draft, *, edited=True):
        writer.check_effect_directory(draft.path)
        relative = writer.relative(draft.path)
        receipt = _verify(
            self._reader,
            draft.path,
            relative,
            draft.header,
            draft.body,
            draft.ref,
        )
        path, raw = self._reader.read_bytes(draft.path)
        if path != draft.path or (
            edited and raw != writer.encode(draft.header, draft.body)
        ):
            raise RuntimeError(
                "C218 authored carrier readback differs from the plan"
            )
        return {
            "source": {
                **receipt,
                "header": parse_carrier(raw, path).frontmatter,
            }
        }


class _Planning:
    def __init__(self, reader, writer, placement):
        self.reader, self.writer, self.placement = reader, writer, placement
        self.population: dict[str, tuple] = {}
        self.sources: set[Path] = set()
        self.changes: list[FileChange] = []
        self.candidates: list[tuple] = []

    def component_directory(self, component):
        return self.placement.resolve(component).path

    def _history(self, atom_id):
        if atom_id not in self.population:
            revisions = []
            for name in self.reader.revision_names(atom_id):
                if not name.path.is_relative_to(self.reader.control_root):
                    raise ValueError(
                        "Project Declaration is not a lifecycle target"
                    )
                carrier = self.reader.read(name.path)
                version, status = checked_identity(carrier.header, name)
                if carrier.header["atom_family"] != "SPEC" or status not in {
                    "active",
                    "ready",
                    "draft",
                    "archived",
                }:
                    raise ValueError(
                        "Invalid Specification revision in file history"
                    )
                revisions.append(
                    (
                        require_version(version),
                        status,
                        carrier.path,
                        carrier.digest,
                    )
                )
            if len({row[0] for row in revisions}) != len(revisions):
                raise ValueError(
                    "Duplicate version in the Project revision history"
                )
            self.population[atom_id] = tuple(sorted(revisions))
        return self.population[atom_id]

    def _source(self, atom_id, version, *, draft=False, status_request=False):
        rows = self._history(atom_id)
        if status_request:
            matches = [
                row
                for row in rows
                if (
                    row[0] == version
                    if version is not None
                    else row[1] in {"ready", "active"}
                )
            ]
            if len(matches) != 1:
                raise ValueError(
                    "Expected one Current or exact status revision"
                )
            source = self.reader.read(matches[0][2])
        else:
            ref = atom_id if version is None else f"{atom_id}@{version}"
            if draft:
                ref += "-draft"
            source, _ = self.reader.select(self.reader.reference(ref))
        state = source.header["state"]
        if (
            state["version"],
            state["status"],
            source.path,
            source.digest,
        ) not in rows:
            raise ValueError(
                "Selected carrier differs from the exact revision population"
            )
        self.sources.add(source.path)
        return source

    def _candidate(self, path, header, body):
        owner = _component(header)
        self.component_directory(owner)
        self.candidates.append((path, self.writer.encode(header, body), owner))

    def _change(self, change, *, validate=True):
        path, raw = self.reader.read_bytes(change.source)
        digest = sha256(raw).hexdigest()
        if path != change.source or (
            change.source_digest is not None and digest != change.source_digest
        ):
            raise ValueError(f"Planned C218 source changed: {change.source}")
        self.changes.append(replace(change, source_digest=digest))
        if change.header is not None:
            if change.content is None:
                raise ValueError("Missing complete proposed carrier")
            if validate:
                self._candidate(
                    change.destination, change.header, change.content
                )

    def draft(self, request, marker):
        source = None
        editing = isinstance(request, EditDraft)
        if isinstance(request, CreateDraft):
            fields = {
                "atom_family": "SPEC",
                "container": {"component": request.owner},
                "tier": request.tier,
                "context": {
                    "template": request.template,
                    "viewpoint": request.viewpoint,
                },
            }
            atom_id, version = self._fresh_id(), 1
        else:
            source = self._source(
                request.atom_id,
                request.version,
                draft=editing or request.status == "draft",
            )
            fields = _draft_fields({}, source)
            atom_id, version = self._derive_identity(request, fields, source)
        header = _identify(fields, atom_id, version, clock=lambda: marker)
        title, body = _draft_body(source, request.summary, request.content)
        if editing:
            assert source is not None
            prepare_edit(header, body, source, request.expected_updated_at)
            if marker == request.expected_updated_at and (header, body) != (
                source.header,
                source.content,
            ):
                raise ValueError("A changed Draft needs a new update marker")
        owner = self.component_directory(_component(header))
        target = self.writer.destination(header, title, owner, None)
        if editing:
            assert source is not None
            self._edit(source, target, header, body)
        else:
            self._candidate(target, header, body)
        return _Draft(
            target, header, body, f"{atom_id}@{version}-draft", not editing
        )

    def _fresh_id(self):
        atom_id = self.reader.next_id("S")
        if self._history(atom_id):
            raise ValueError("Fresh Atom ID is already occupied")
        return atom_id

    def _derive_identity(self, request, fields, source):
        """Record the exact Stage 1 predecessor revision, even for a Draft source."""
        if isinstance(request, EditDraft):
            return request.atom_id, request.version
        assert isinstance(request, DeriveDraft)
        if request.copy:
            if "relations" in fields:
                fields["relations"].pop("IS_REPLACEMENT_FOR", None)
            return self._fresh_id(), 1
        version = require_version(self._history(request.atom_id)[-1][0] + 1)
        relations = fields.setdefault("relations", {})
        history = relations.get("IS_REPLACEMENT_FOR", [])
        if not isinstance(history, list) or not all(
            isinstance(item, str) for item in history
        ):
            raise ValueError("Expected exact replacement references")
        relations["IS_REPLACEMENT_FOR"] = list(
            dict.fromkeys(
                [
                    *history,
                    f"{request.atom_id}@{source.header['state']['version']}",
                ]
            )
        )
        return request.atom_id, version

    def _edit(self, source, target, header, body):
        if (source.path, source.header, source.content) == (
            target,
            header,
            body,
        ):
            self._candidate(target, header, body)
            return
        self._change(
            FileChange(source.path, target, header, body, source.digest)
        )
        for original, destination, _ in companion_moves(
            self.reader, source, target
        ):
            self._change(FileChange(original, destination))

    def status(self, request):
        source = self._source(
            request.atom_id, request.version, status_request=True
        )
        owner = self.component_directory(_component(source.header))
        move = check_transition(source, request.target_status)
        revisions = Revisions(self.reader)
        links, archived = self._replacement_plan(source, move, revisions)
        effects = plan_status(
            self.reader,
            self.writer,
            self,
            revisions,
            source,
            move,
            validate=False,
            replacement_targets=lambda *_: archived,
        )
        if move.validate_revision:
            title = summary_line(source.content)
            if (
                self.writer.destination(source.header, title, owner, None)
                != source.path
            ):
                raise ValueError(
                    "Source differs from its authored native path"
                )
            if move.archive_replaced_revisions:
                revisions.require_consistent_summary(source, title)
        for atom_id in revisions.entries:
            self._history(atom_id)
        for index, effect in enumerate(effects):
            self._change(
                effect.change(), validate=index == 0 and move.validate_revision
            )
        saved = effects[0]
        assert saved.header is not None
        state = saved.header["state"]
        version = source.header["state"]["version"]
        if (
            saved.header["atom_id"] != request.atom_id
            or state["version"] != version
            or state["status"] != move.carrier_status
        ):
            raise ValueError(
                "Planned carrier disagrees with the requested transition"
            )
        archive_refs = [
            _ref(effect.original)
            for effect in effects[1:]
            if effect.kind == "archived" and effect.original is not None
        ]
        return _Status(
            saved,
            f"{request.atom_id}@{version}",
            {
                "source": {
                    "id": request.atom_id,
                    "version": version,
                    "status": source.header["state"]["status"],
                },
                "target": move.carrier_status,
                "validateRevision": move.validate_revision,
                "archiveReplaced": move.archive_replaced_revisions,
                "population": self._status_population(),
                "links": links,
                "archived": archive_refs,
            },
        )

    def _status_population(self):
        result = []
        for atom_id, entries in sorted(self.population.items()):
            for version, status, path, digest in entries:
                carrier = self.reader.read(path)
                if carrier.digest != digest:
                    raise ValueError(
                        f"Status population changed during planning: {path}"
                    )
                result.append(
                    {
                        "id": atom_id,
                        "version": version,
                        "status": status,
                        "summary": summary_line(
                            carrier.content, required=False
                        ),
                    }
                )
        return result

    def _replacement_plan(self, source, move, revisions):
        if not move.archive_replaced_revisions:
            return [], []
        atom_id = source.header["atom_id"]
        archived = {
            item.path: item
            for item in revisions.published(atom_id)
            if item.path != source.path
        }
        links = []
        for link in source.header.get("relations", {}).get(
            "IS_REPLACEMENT_FOR", []
        ):
            reference = self.reader.reference(link)
            self._history(reference.atom_id)
            revision = revisions.target(link)
            if revision is None:
                raise ValueError(
                    f"Expected an exact replacement revision: {link}"
                )
            if revision.path == source.path:
                raise ValueError("A revision cannot replace itself")
            links.append(_ref(revision))
            if revision.header["state"]["status"] != "archived":
                archived[revision.path] = revision
        return links, [self.reader.read(path) for path in sorted(archived)]


def _ref(carrier):
    return carrier.header["atom_id"], carrier.header["state"]["version"]


def _component(header):
    container = header.get("container")
    if (
        not isinstance(container, dict)
        or container.keys() != {"component"}
        or header.get("atom_family") != "SPEC"
    ):
        raise ValueError(
            "C218 requires a Component-owned Specification for authoring"
        )
    return container["component"]


def _after_digest(writer, change):
    if change.header is not None:
        return sha256(writer.encode(change.header, change.content)).hexdigest()
    return change.source_digest
