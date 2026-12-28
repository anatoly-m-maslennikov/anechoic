"""C218 owns exact Specification Draft effects in the admitted Project."""

from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from threading import get_ident

from ENGINE_STUDIO_C200.LIBRARIES.carrier_read__shared import parse_carrier

from .ATOM_FILE_READER.atom_file_reader__shared import (
    AtomFileReader,
    read_project_bytes,
)
from .ATOM_FILE_WRITER.atom_file_writer__shared import (
    AtomFileWriter,
    ProjectWriteDenied,
)
from .CHANGE_ATOM_STATUS.change_atom_status__shared import change_atom_status
from .CREATE_UPDATE_ATOM.create_update_atom__shared import (
    _draft_body,
    _draft_fields,
    _identify,
    _verify,
    create_update_atom,
)
from .decision_requests import (
    CreateDraft,
    DeriveDraft,
    EditDraft,
    parse_request,
    require_version,
)
from .write_preflight import ExactCreate, WritePreflight


class WriteScope:
    def __init__(self, control, scratch):
        self.control, self.scratch = control, scratch

    def check_path(self, path):
        if not path.is_relative_to(self.control) and not path.is_relative_to(
            self.scratch
        ):
            raise ProjectWriteDenied(
                "C218 write is outside this Project control tree"
            )


class Writer(AtomFileWriter):
    def __init__(self, root, control, scope, admission):
        super().__init__(root, control, write_grant=scope)
        self.admission = admission
        self._guard_thread: int | None = None

    @contextmanager
    def guard(self, preflight=None, *, recover_interrupted=False):
        if recover_interrupted:
            raise ProjectWriteDenied("C218 cannot recover interrupted writes")
        with super().guard(preflight, recover_interrupted=False):
            self._guard_thread = get_ident()
            try:
                yield
            finally:
                self._guard_thread = None

    def create(self, destination, header, content):
        relative = self.effect_path(destination)
        recheck = (
            self._recheck_exact_create
            if self._guard_thread == get_ident()
            else None
        )
        self.admission.admit_create(
            self.encode(header, content), relative, recheck_files=recheck
        )
        return super().create(destination, header, content)

    def _recheck_exact_create(self, plan: ExactCreate) -> None:
        source = self.effect_path(plan.source)
        if source == plan.destination:
            raise ValueError(
                "The checked C218 create cannot replace its source"
            )
        path, raw = read_project_bytes(self.root, source)
        if path != self.root / source or raw != plan.source_bytes:
            raise ValueError("The checked C218 source changed before create")
        if self.occupied(plan.destination):
            raise ValueError("The checked C218 destination is occupied")

    @contextmanager
    def changes(self, changes):
        changes = tuple(changes)
        if (
            len(changes) != 1
            or changes[0].header is None
            or changes[0].content is None
            or changes[0].raw is not None
        ):
            raise ValueError(
                "The bound validator did not admit the complete file effect set"
            )
        (change,) = changes
        self.effect_path(change.source)
        self.effect_path(change.destination)
        self.admission.admit(self.encode(change.header, change.content))
        with super().changes(changes):
            yield


class CheckedBasis:
    def __init__(self, basis, admit):
        self.basis, self.admit = basis, admit

    def component_directory(self, component):
        return self.basis.component_directory(component)

    def template_validator(self, family, template):
        validate = self.basis.template_validator(family, template)

        def check(header, body):
            validate(header, body)
            self.admit.checked(AtomFileWriter.encode(header, body))

        return check


class DecisionFiles:
    def __init__(self, selection, basis):
        admitted = basis.owner.admission
        if (selection.root, selection.control, selection.declaration) != (
            admitted.project_root,
            admitted.control_root,
            admitted.project_declaration,
        ):
            raise ValueError("C218 requires a matching Project file scope")
        self.basis = basis
        self.reader = AtomFileReader(
            selection.root, selection.prefix, control_root=selection.control
        )
        self.scope = WriteScope(
            selection.control, selection.root / ".anechoic_tmp/atom_lifecycle"
        )

    def invoke(self, tool, arguments):
        request = parse_request(tool, arguments)
        with self.basis.owner._lifecycle:
            _, model = self.basis.verify()
            return self._apply(request, model)

    def _population(self, atom_id):
        rows = []
        for name in self.reader.revision_names(atom_id):
            state = self.reader.read_revision(name).header["state"]
            rows.append(
                (require_version(state["version"]), state["status"], name.path)
            )
        if len({version for version, _, _ in rows}) != len(rows):
            raise ValueError(
                "Duplicate version in the Project revision history"
            )
        return tuple(sorted(rows))

    def _select_file(self, ref):
        source, _ = self.reader.select(self.reader.reference(ref))
        path, raw = self.reader.read_bytes(source.path)
        if (
            path != source.path
            or sha256(raw).hexdigest() != source.digest
            or source.header["atom_family"] != "SPEC"
        ):
            raise ValueError("Selected Specification revision changed")
        return source, raw

    def _derive(self, request, model, marker):
        ref = (
            request.atom_id
            if request.version is None
            else f"{request.atom_id}@{request.version}"
        )
        if request.status == "draft":
            ref += "-draft"
        source, raw = self._select_file(ref)
        population = self._population(request.atom_id)
        state = source.header["state"]
        version = state["version"]
        if (version, state["status"], source.path) not in population:
            raise ValueError(
                "Source is not in the selected Project revision history"
            )
        fields = _draft_fields({}, source)
        container = fields.get("container")
        if not isinstance(container, dict) or container.keys() != {
            "component"
        }:
            raise ValueError(
                "Derived Specification requires a committed Component placement"
            )

        def recheck():
            if (
                self.basis.verify()[1] != model
                or self.basis.component_directory(container["component"])
                != owner
            ):
                raise ValueError(
                    "Project Model or placement changed before file dispatch"
                )
            if self._population(request.atom_id) != population or (
                request.copy and self._population(atom_id)
            ):
                raise ValueError(
                    "Target revision history changed before file dispatch"
                )

        admission = WritePreflight(recheck)
        writer = Writer(
            self.reader.root, self.scope.control, self.scope, admission
        )
        with writer.guard(lambda: writer.effect_path(source.path)):
            if request.copy:
                atom_id, version = self.reader.next_id("S"), 1
                if "relations" in fields:
                    fields["relations"].pop("IS_REPLACEMENT_FOR", None)
            else:
                atom_id, version = (
                    request.atom_id,
                    require_version(population[-1][0] + 1),
                )
                relations = fields.setdefault("relations", {})
                history = relations.get("IS_REPLACEMENT_FOR", [])
                relations["IS_REPLACEMENT_FOR"] = list(
                    dict.fromkeys([*history, f"{atom_id}@{state['version']}"])
                )
            fields = _identify(fields, atom_id, version, clock=lambda: marker)
            summary, body = _draft_body(
                source, request.summary, request.content
            )
            self.basis.validate(fields, body)
            owner = self.basis.component_directory(container["component"])
            destination = writer.effect_path(
                writer.destination(fields, summary, owner, None)
            )
            ref_id = f"{atom_id}@{version}-draft"
            if not destination.name.startswith(ref_id + "-"):
                raise ValueError(
                    "Derived filename disagrees with Draft reference"
                )
            admission.checked_create(
                writer.encode(fields, body),
                ExactCreate(destination, writer.effect_path(source.path), raw),
            )
            saved = writer.create(destination, fields, body)
            return _verify(
                self.reader, saved, destination, fields, body, ref_id
            )

    def _apply(self, request, model):
        files = placement = None

        def recheck():
            if self.basis.verify()[1] != model:
                raise ValueError("Project Model changed before file dispatch")
            if placement is not None:
                component, owner = placement
                if self.basis.component_directory(component) != owner:
                    raise ValueError(
                        "Project placement changed before dispatch"
                    )
            if files is not None:
                source, raw, atom_id, population = files
                if (
                    self.reader.read_bytes(source.path) != (source.path, raw)
                    or self._population(atom_id) != population
                ):
                    raise ValueError(
                        "Project file inputs changed before dispatch"
                    )

        admission = WritePreflight(recheck)
        basis = CheckedBasis(self.basis, admission)
        writer = Writer(
            self.reader.root, self.scope.control, self.scope, admission
        )
        marker = datetime.now(UTC).isoformat(timespec="seconds")
        if isinstance(request, DeriveDraft):
            result = self._derive(request, model, marker)
        elif isinstance(request, CreateDraft):
            placement = (
                request.owner,
                self.basis.component_directory(request.owner),
            )
            result = create_update_atom(
                self.reader,
                writer,
                basis,
                header={
                    "atom_family": "SPEC",
                    "container": {"component": request.owner},
                    "tier": request.tier,
                    "context": {
                        "template": request.template,
                        "viewpoint": request.viewpoint,
                    },
                },
                summary=request.summary,
                content=request.content,
                clock=lambda: marker,
            )
        else:
            exact = f"{request.atom_id}@{request.version}-draft"
            source, raw = self._select_file(exact)
            population = self._population(request.atom_id)
            component = source.header["container"]["component"]
            placement = (component, self.basis.component_directory(component))
            files = (source, raw, request.atom_id, population)
            if isinstance(request, EditDraft):
                result = self._edit(request, exact, writer, basis, marker)
            else:
                result = change_atom_status(
                    self.reader,
                    writer,
                    basis,
                    atom_id=request.atom_id,
                    version=request.version,
                    target_status="ready",
                )
                saved = result["saved"]
                return {"ref_id": f"{saved['atom_id']}@{saved['version']}"}
        return self._confirm_written_source(result)

    def _edit(self, request, exact, writer, basis, marker):
        if marker == request.expected_updated_at:
            raise ValueError("A changed Draft needs a new update marker")
        return create_update_atom(
            self.reader,
            writer,
            basis,
            atom_id=exact,
            edit=True,
            expected_updated_at=request.expected_updated_at,
            summary=request.summary,
            content=request.content,
            clock=lambda: marker,
        )

    def _confirm_written_source(self, result):
        try:
            path, raw = self.reader.read_bytes(
                self.reader.root / result["path"]
            )
            carrier = parse_carrier(raw, path)
        except (OSError, ValueError) as error:
            raise RuntimeError("Cannot confirm the written source") from error
        if (
            carrier.metadata != result["header"]
            or carrier.body != result["content"]
        ):
            raise RuntimeError(
                "Confirmed file readback does not match the saved carrier"
            )
        return {"source": {**result, "header": carrier.frontmatter}}
