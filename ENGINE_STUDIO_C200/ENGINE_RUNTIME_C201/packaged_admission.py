"""Bind packaged startup to each fixed Project database and installed Canon."""

import json
import os
from dataclasses import dataclass as record
from dataclasses import field
from functools import partial
from pathlib import Path
from threading import RLock
from uuid import uuid4

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    DatabaseOutcomeUnknown,
)
from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.read_only.read_only__shared import (
    BoundReadAdapter,
)

from ..API_BACKEND_C206.IWE_CONSOLE_SERVICES_C221.query_run__shared import (
    QueryPort,
)
from ..LIBRARIES.schema_setup.schema_setup__shared import (
    OwnerCatalog,
    OwnerSetup,
    prepare_owned_schema,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
    ProjectionJob,
    PublishedLayout,
    verify_retained_projection_layout,
)
from ..PROCESSORS_C204.PROJECT_STRUCTURE_C214.regular_structure import (
    StructureStore,
    publish_structure,
)
from ..SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
)
from ..TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.decision_basis import (
    DecisionBasis,
)
from ..TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.decision_files__shared import (
    DecisionFiles,
)
from ._c202_process import SharedC202
from ._live_admission import BoundProjectAdmission, _AdapterCredential
from ._loader_launch import project_launch_row
from ._project_database_intake import (
    admit_project_database,
    prepare_fresh_database_directory,
)
from ._retained_database_basis import RetainedOwner, verify_retained_basis
from ._staging_binding import canonical_directory, verify_project_declaration
from .foreground_projection import (
    ForegroundStart,
    ProjectionStartup,
    _ProjectingContext,
)
from .live_project_owner import StartupUncertain
from .project_discovery import ProjectSelection
from .startup_grants import (
    OwnerGrants,
    _FreshProjectBinding,
    _plan_shared_startup_grants,
    _ProjectGrants,
    _RetainedProjectBinding,
    _RetainedProjectGrants,
)
from .tool_dispatch_http import ProjectToolPorts


def _admit_database_intakes(selections, run_dir):
    for selected in selections:
        if selected.control.parent != selected.root or not canonical_directory(
            selected.control
        ):
            raise ValueError("Expected the admitted Project control directory")
        verify_project_declaration(
            selected.root, selected.control, selected.declaration
        )
    intakes = tuple(admit_project_database(selected.root) for selected in selections)
    pins = [i.expected_file_identity for i in intakes if i.branch == "existing"]
    if len({i.target for i in intakes}) != len(selections) or len(set(pins)) != len(
        pins
    ):
        raise ValueError("Enabled Projects require distinct database files")
    if any(run_dir.is_relative_to(i.target.parent) for i in intakes):
        raise ValueError(
            "Launch state must be separate from the Project database directory"
        )
    return intakes


def install_schema(adapter, writer, grant, catalog, invocation):
    receipt = prepare_owned_schema(
        OwnerSetup(adapter, writer, grant, catalog, catalog.basis), invocation
    )
    if (
        receipt.writer != writer
        or receipt.owner != catalog.owner
        or receipt.basis != catalog.basis
        or receipt.tables != catalog.tables
        or receipt.views != catalog.views
        or receipt.transaction_id != f"{invocation}/schema"
        or not receipt.commit_id
    ):
        raise RuntimeError("Expected a confirmed owner schema receipt")
    return receipt


def require_batch(grant) -> BatchAdmissionContext:
    if not isinstance(grant, BatchAdmissionContext):
        raise TypeError("Expected a separately scoped startup batch grant")
    return grant


def open_schema(adapter_for, issued: OwnerGrants, catalog, invocation):
    setup = require_batch(issued.statements[0])
    adapter = adapter_for(issued.opening)
    writer = adapter.open_write(f"{invocation}/open")
    install_schema(adapter, writer, setup, catalog, invocation)
    return adapter, writer


class PackagedProject(_ProjectingContext[BoundProjectAdmission]):
    def __init__(
        self,
        admission,
        projection,
        selected,
        structure,
        grants,
        query,
        require_database,
    ):
        super().__init__(admission, projection)
        self._selection = selected
        self._structure = structure
        self._tool_grants = grants
        self._query_grants = query
        self._require_database = require_database

    def _alive(self):
        self._require_database()

    def _start_database(self):
        self._alive()

    def prepare_resident_loader(self) -> tuple[dict[str, object], None]:
        """Settle fresh schema and Model before the external loader opens a writer."""
        with self._lifecycle:
            if self._started or self._stopped:
                raise RuntimeError("This admitted Project already attempted startup")
            self._started = True
            self.admission.verify()
            try:
                self._start_database()
                self._prepare_database_for_loader("fresh")
            except DatabaseOutcomeUnknown as error:
                self.uncertain = True
                raise StartupUncertain(
                    "C202 startup outcome unknown; no replay"
                ) from error
            return project_launch_row(self._selection, self.admission), None

    def start_selected(self) -> ForegroundStart:
        return self.start_with_projection("fresh", "startup", "g1")

    def bind_lifecycle(self):
        return self._bind_fresh_tools(self)

    def _bind_fresh_tools(self, ready_owner):
        if ready_owner.admission is not self.admission:
            raise ValueError("Tool binding does not match the admitted Project")
        if self._structure is None or self._tool_grants is None:
            return None
        with ready_owner._lifecycle:
            publication = ready_owner.readiness
            if publication is None:
                raise RuntimeError(
                    "C218 startup requires the committed foreground publication"
                )
            invocation = f"{uuid4().hex}/C214"
            write, read, author = self._tool_grants
            adapter, writer = open_schema(
                self._adapter, write, self._structure, invocation
            )
            reader_adapter = self._adapter(read.opening)
            reader = reader_adapter.open_read(f"{invocation}/read")
            store = StructureStore(
                reader_adapter,
                reader,
                read.statements[0],
                adapter,
                writer,
                require_batch(write.statements[1]),
            )
            receipt = publish_structure(store, invocation, publication.job.model_basis)
            if (
                receipt.writer != writer
                or receipt.server_instance != self.admission.server_instance
                or receipt.model_basis != publication.job.model_basis
                or not receipt.structure_basis
                or receipt.transaction != f"{invocation}/structure"
                or not receipt.commit_id
                or ready_owner.readiness != publication
            ):
                raise RuntimeError(
                    "Expected a C214 commit for the held foreground publication"
                )
            native = self._adapter(author.opening)
            author_handle = native.open_read(f"{invocation}/C218")
            basis = DecisionBasis(
                ready_owner,
                native,
                author_handle,
                author.statements[0],
                ready_owner.committed_model_image,
            )
            basis.verify()
            lifecycle = DecisionFiles(self._selection, basis)
            query = self._query_grants
            if query is None:
                raise RuntimeError("Expected the packaged query reader grant")
            query_adapter = self._adapter(query.opening)
            query_handle = query_adapter.open_read(f"{invocation}/C221")
            (read_query,) = query.statements
            query_reader = BoundReadAdapter(query_adapter, query_handle, read_query)

            return ProjectToolPorts(lifecycle, QueryPort(ready_owner, query_reader.read))


@record(frozen=True, slots=True)
class _RetainedAdmission:
    project_root: Path
    control_root: Path
    project_declaration: Path
    database_path: Path
    scope: Scope
    socket_path: Path
    server_instance: str


@record(frozen=True, slots=True)
class _ResidentRetainedAdmission(_RetainedAdmission):
    c209_bearer: str = field(repr=False)
    writer: AdmissionContext
    statement: AdmissionContext
    batch: BatchAdmissionContext


class RetainedStartupUnavailable(RuntimeError):
    """Preflight settled; the default supervisor still cannot start retained."""


class _RetainedProject:
    """A single-use RO preflight, not a Project that can stage or serve."""

    def __init__(self, admission, verify):
        self.admission = admission
        self._verify = verify
        self._started = False
        self._stopped = False
        self._lifecycle = RLock()

    @property
    def readiness(self):
        return None

    def start_selected(self) -> ForegroundStart:
        with self._lifecycle:
            self._verify_once()
            raise RetainedStartupUnavailable(
                "Default supervisor does not use resident C211 foreground settlement "
                "and the C217 committed-staging handoff"
            )

    def _verify_once(self):
        if self._started or self._stopped:
            raise RuntimeError("Retained Project preflight is single-use")
        self._started = True
        return self._verify()

    def stop(self):
        with self._lifecycle:
            self._stopped = True


class _ResidentRetainedProject(_RetainedProject):
    """Existing-file branch of isolated resident startup; no fresh setup path."""

    admission: _ResidentRetainedAdmission

    def __init__(
        self,
        admission: _ResidentRetainedAdmission,
        verify,
        selected,
        projection,
        adapter_for,
        alive,
    ):
        super().__init__(admission, verify)
        projection.verify(admission)
        self._selection = selected
        self._projection = projection
        self._adapter = adapter_for
        self._alive = alive

    def prepare_resident_loader(self) -> tuple[dict[str, object], PublishedLayout]:
        with self._lifecycle:
            layout = self._verify_once()
            if not isinstance(layout, PublishedLayout):
                raise TypeError(
                    "Resident retained startup needs a verified C217 layout"
                )
            return project_launch_row(self._selection, self.admission), layout


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class InstalledStartup:
    binary: Path
    image: InstanceOf[ImageBasis]
    loader: InstanceOf[OwnerCatalog]
    projector: InstanceOf[OwnerCatalog]
    model: InstanceOf[OwnerCatalog]
    structure: InstanceOf[OwnerCatalog] | None = None

    def bootstrap(self, adapter_for, issued: OwnerGrants, invocation, verified):
        verified.recheck(self.image)
        templates = verified.document["templates"]
        if not templates or len({row["id"] for row in templates}) != len(templates):
            raise ValueError("Expected a nonempty, unique installed Template catalog")
        adapter, writer = open_schema(
            adapter_for, issued, self.model, f"{invocation}/C213"
        )
        statements = [
            (
                "INSERT INTO canon.mrt_model (basis, model) VALUES (?, ?::JSON)",
                [
                    verified.basis,
                    json.dumps(verified.document, ensure_ascii=False),
                ],
            )
        ]
        statements.extend(
            (
                "INSERT INTO canon.mrt_resolved_templates (id, basis, template) VALUES (?, ?, ?::JSON)",
                [
                    row["id"],
                    verified.basis,
                    json.dumps(row, ensure_ascii=False),
                ],
            )
            for row in templates
        )
        transaction = f"{invocation}/bootstrap"
        grant = require_batch(issued.statements[1])
        reply = adapter.write_sql(
            writer,
            transaction,
            transaction,
            statements=statements,
            batch_context=grant,
        )["outcome"]
        if (
            reply["transaction_id"] != transaction
            or reply["connection_id"] != writer.connection_id
            or not reply["commit_id"]
        ):
            raise RuntimeError("Expected a confirmed C213 bootstrap commit")

    def prepare_projects(
        self,
        selections: tuple[ProjectSelection, ...],
        run_dir: Path,
        *,
        resident_staging: bool = False,
    ):
        """Admit fixed paths; only the isolated resident caller requests retained RW."""
        if not selections:
            raise ValueError("Packaged Studio requires at least one enabled Project")
        if not self.binary.is_absolute() or not self.binary.is_file():
            raise ValueError("Expected an installed C202 binary")
        if len({(s.root, s.control, s.declaration) for s in selections}) != len(
            selections
        ):
            raise ValueError(
                "Enabled Projects require distinct exact Project selections"
            )
        socket = run_dir / "db.sock"
        if socket.exists() or socket.is_symlink():
            raise ValueError("Expected an unused shared C202 socket path")
        intakes = _admit_database_intakes(selections, run_dir)
        verified = self.image.verify()
        bindings: list[_FreshProjectBinding | _RetainedProjectBinding] = []
        for selected, intake in zip(selections, intakes, strict=True):
            scope = Scope(selected.prefix, "studio", str(uuid4()))
            if intake.branch == "existing":
                bindings.append(_RetainedProjectBinding(intake, scope))
            else:
                prepare_fresh_database_directory(intake)
                bindings.append(
                    _FreshProjectBinding(
                        intake.target, scope, lifecycle=self.structure is not None
                    )
                )
        config, grants = _plan_shared_startup_grants(
            tuple(bindings), resident_staging=resident_staging
        )
        grant_file = run_dir / "c202-grants.json"
        instance = config["server_instance"]
        database = SharedC202(self.binary, socket, grant_file, instance)
        if len({b.scope.instance_id for b in bindings}) != len(selections) or len(
            {g.storage_id for g in grants}
        ) != len(selections):
            raise ValueError(
                "Enabled Projects require distinct exact database and instance bindings"
            )
        owners = tuple(
            self._bind(
                selected,
                binding,
                issued,
                config,
                socket,
                verified,
                database.require_ready,
            )
            for selected, binding, issued in zip(
                selections, bindings, grants, strict=True
            )
        )
        fd = os.open(grant_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(config, stream)
        return owners, database.running()

    def _bind(
        self, selected, binding, issued, config, socket, verified, require_database
    ):
        if isinstance(binding, _RetainedProjectBinding) and isinstance(
            issued, _RetainedProjectGrants
        ):
            return self._bind_retained(
                selected,
                binding,
                issued,
                config["server_instance"],
                socket,
                verified,
                require_database,
            )
        if not isinstance(binding, _FreshProjectBinding) or not isinstance(
            issued, _ProjectGrants
        ):
            raise TypeError("Project startup grants do not match the admitted branch")
        setup = require_batch(issued.loader.statements[0])
        statement = issued.loader.statements[1]
        batch = require_batch(issued.loader.statements[2])
        publish = require_batch(issued.projection_write.statements[1])

        def catalog(loader_adapter, loader_writer, mode, invocation):
            if mode != "fresh":
                raise ValueError(
                    "Packaged startup currently admits only a fresh database"
                )
            receipt = install_schema(
                loader_adapter, loader_writer, setup, self.loader, invocation
            )
            open_schema(
                owner._adapter,
                issued.projection_write,
                self.projector,
                f"{invocation}/C217",
            )
            self.bootstrap(owner._adapter, issued.model, invocation, verified)
            return receipt

        admission = BoundProjectAdmission(
            selected.root,
            selected.control,
            binding.database,
            binding.scope,
            socket,
            config["server_instance"],
            issued.adapter_bearer,
            issued.create,
            issued.loader.opening,
            statement,
            batch,
            catalog,
            self.loader.basis,
            project_declaration=selected.declaration,
        )
        admission.verify_grants(config)
        job = ProjectionJob(
            "foreground", "declared-project", "packaged-studio", verified.basis
        )
        projection = ProjectionStartup(
            job,
            self.image,
            issued.projection_read.opening,
            issued.projection_write.opening,
            issued.projection_read.statements[0],
            publish,
            selected.identity,
        )
        owner = PackagedProject(
            admission,
            projection,
            selected,
            self.structure,
            issued.lifecycle,
            issued.query,
            require_database,
        )
        return owner

    def _bind_retained(
        self,
        selected,
        binding,
        issued,
        server_instance,
        socket,
        verified,
        require_database,
    ):
        admission_fields = (
            selected.root,
            selected.control,
            selected.declaration,
            binding.intake.target,
            binding.scope,
            socket,
            server_instance,
        )

        def adapters(*operations: str):
            credential = _AdapterCredential(
                socket,
                binding.scope.instance_id,
                "C209",
                issued.adapter_bearer,
                ("open_database", "execute_query", *operations),
            )
            return partial(
                C209Adapter,
                socket,
                credential=credential,
                server_instance=server_instance,
            )

        read_adapter_for = adapters()

        def preflight():
            require_database()
            verified.recheck(self.image)
            invocation = f"retained-{uuid4().hex}"
            read = verify_retained_basis(
                read_adapter_for,
                invocation,
                verified,
                loader=RetainedOwner(self.loader, self.loader.basis, issued.loader),
                projection=RetainedOwner(
                    self.projector, self.projector.basis, issued.projection
                ),
                model=RetainedOwner(self.model, self.model.basis, issued.model),
            )
            layout = verify_retained_projection_layout(
                read,
                invocation,
                self.image,
                self.projector,
                self.projector.basis,
                project_config=True,  # Packaged admission requires a Project Declaration.
            )
            verified.recheck(self.image)
            require_database()
            return layout

        resident = issued.resident
        if resident is None:
            return _RetainedProject(_RetainedAdmission(*admission_fields), preflight)
        statement, batch = resident.loader_write.statements
        (publish,) = resident.projection_write.statements
        admission = _ResidentRetainedAdmission(
            *admission_fields,
            issued.adapter_bearer,
            resident.loader_write.opening,
            statement,
            require_batch(batch),
        )
        projection = ProjectionStartup(
            ProjectionJob(
                "foreground", "declared-project", "packaged-studio", verified.basis
            ),
            self.image,
            issued.projection.opening,
            resident.projection_write.opening,
            issued.projection.statements[0],
            require_batch(publish),
            selected.identity,
        )
        return _ResidentRetainedProject(
            admission,
            preflight,
            selected,
            projection,
            adapters("execute_query_batch"),
            require_database,
        )
