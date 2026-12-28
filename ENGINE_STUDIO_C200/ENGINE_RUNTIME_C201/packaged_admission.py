"""Bind packaged startup to each fixed Project database and installed Canon."""

import json
import os
from dataclasses import field
from functools import partial
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Never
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
    prepare_packaged_atomic_projection,
    verify_retained_projection_layout,
)
from ..PROCESSORS_C204.PROJECT_STRUCTURE_C214.regular_structure import (
    StructureCommit,
    StructureStore,
    publish_structure,
    settle_retained_structure,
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
from ._project_startup_basis import (
    ProjectDatabaseSetup,
    ProjectionStartup,
    StartupUncertain,
)
from ._retained_database_basis import RetainedOwner, verify_retained_basis
from ._staging_binding import canonical_directory, verify_project_declaration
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
    intakes = tuple(
        admit_project_database(selected.root) for selected in selections
    )
    pins = [
        i.expected_file_identity for i in intakes if i.branch == "existing"
    ]
    if len({i.target for i in intakes}) != len(selections) or len(
        set(pins)
    ) != len(pins):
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


def _prepare_atomic_launch(owner, catalog, startup_read, invocation, *, fresh):
    config = owner._projection
    adapter = owner._adapter(config.read_open)
    reader = adapter.open_read(f"{invocation}/open-ro")
    install = None
    if fresh:
        writer_adapter = owner._adapter(config.write_open)
        writer = writer_adapter.open_write(f"{invocation}/open-rw")
        install = (writer_adapter, writer, config.publish)
    projection = prepare_packaged_atomic_projection(
        config.image,
        catalog,
        adapter=adapter,
        reader=reader,
        context=config.read,
        invocation=invocation,
        declaration=str(owner._selection.declaration),
        install_layout=install,
    )
    row = project_launch_row(
        owner._selection, owner.admission, projection=projection
    )
    runtime = owner._adapter(startup_read.opening)
    startup_handle = runtime.open_read(f"{invocation}/C201")
    (read_context,) = startup_read.statements
    return row, (runtime, startup_handle, read_context)


def _bind_project_ports(owner, ready_owner, author, query, invocation):
    native = owner._adapter(author.opening)
    author_handle = native.open_read(f"{invocation}/C218")
    basis = DecisionBasis(
        ready_owner,
        native,
        author_handle,
        author.statements[0],
        ready_owner.committed_model_image,
    )
    basis.verify()
    lifecycle = DecisionFiles(owner._selection, basis)
    if query is None:
        raise RuntimeError("Expected the packaged query reader grant")
    query_adapter = owner._adapter(query.opening)
    query_handle = query_adapter.open_read(f"{invocation}/C221")
    (read_query,) = query.statements
    query_reader = BoundReadAdapter(query_adapter, query_handle, read_query)
    return ProjectToolPorts(
        lifecycle, QueryPort(ready_owner, query_reader.read)
    )


class PackagedProject(ProjectDatabaseSetup[BoundProjectAdmission]):
    def __init__(
        self,
        admission,
        projection,
        selected,
        structure,
        projector,
        grants,
        query,
        startup_read,
        require_database,
    ):
        projection.verify(admission)
        super().__init__(admission)
        self._projection = projection
        self._selection = selected
        self._structure = structure
        self._projector = projector
        self._tool_grants = grants
        self._query_grants = query
        self._startup_read = startup_read
        self._require_database = require_database

    def _alive(self):
        self._require_database()

    @property
    def readiness(self) -> None:
        """Only the resident owner can report Ready after staging settles."""
        return None

    def stop(self) -> None:
        with self._lifecycle:
            self._stopped = True

    def prepare_resident_loader(self) -> tuple[dict[str, object], None]:
        """Settle fresh schema and Model before the external loader opens a writer."""
        with self._lifecycle:
            self._prepare_resident_database()
            return project_launch_row(self._selection, self.admission), None

    def _prepare_resident_database(self):
        if self._started or self._stopped:
            raise RuntimeError(
                "This admitted Project already attempted startup"
            )
        self._started = True
        self.admission.verify()
        try:
            self._alive()
            self._prepare_database_for_loader("fresh")
        except DatabaseOutcomeUnknown as error:
            self.uncertain = True
            raise StartupUncertain(
                "C202 startup outcome unknown; no replay"
            ) from error

    def prepare_atomic_loader(self):
        with self._lifecycle:
            if self._startup_read is None:
                raise RuntimeError(
                    "Atomic startup requires the issued C201 reader"
                )
            self._prepare_resident_database()
            try:
                return _prepare_atomic_launch(
                    self,
                    self._projector,
                    self._startup_read,
                    f"cold-{self.admission.scope.instance_id}",
                    fresh=True,
                )
            except DatabaseOutcomeUnknown as error:
                self.uncertain = True
                raise StartupUncertain(
                    "C217 layout outcome unknown; no replay"
                ) from error

    def bind_atomic_tools(self, ready_owner):
        return self._bind_fresh_tools(ready_owner)

    def _bind_fresh_tools(self, ready_owner):
        if ready_owner.admission is not self.admission:
            raise ValueError(
                "Tool binding does not match the admitted Project"
            )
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
            receipt = publish_structure(
                store, invocation, publication.model_basis
            )
            if (
                receipt.writer != writer
                or receipt.server_instance != self.admission.server_instance
                or receipt.model_basis != publication.model_basis
                or not receipt.structure_basis
                or receipt.transaction != f"{invocation}/structure"
                or not receipt.commit_id
                or ready_owner.readiness != publication
            ):
                raise RuntimeError(
                    "Expected a C214 commit for the held foreground publication"
                )
            return _bind_project_ports(
                self, ready_owner, author, self._query_grants, invocation
            )


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class _RetainedAdmission:
    project_root: Path
    control_root: Path
    project_declaration: Path
    database_path: Path
    scope: InstanceOf[Scope]
    socket_path: Path
    server_instance: str


@dataclass(
    frozen=True,
    slots=True,
    config=ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True),
)
class _ResidentRetainedAdmission(_RetainedAdmission):
    c209_bearer: str = field(repr=False)
    writer: InstanceOf[AdmissionContext]
    statement: InstanceOf[AdmissionContext]
    batch: InstanceOf[BatchAdmissionContext]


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

    def start_selected(self) -> Never:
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
        verify_fixed,
        selected,
        projection,
        projector,
        lifecycle,
        query,
        startup_read,
        adapter_for,
        alive,
    ):
        super().__init__(admission, verify)
        projection.verify(admission)
        self._selection = selected
        self._projection = projection
        self._projector = projector
        self._verify_fixed = verify_fixed
        self._tool_grants = lifecycle
        self._query_grants = query
        self._startup_read = startup_read
        self._adapter = adapter_for
        self._alive = alive

    def prepare_resident_loader(
        self,
    ) -> tuple[dict[str, object], PublishedLayout]:
        with self._lifecycle:
            layout = self._verify_once()
            if not isinstance(layout, PublishedLayout):
                raise TypeError(
                    "Resident retained startup needs a verified C217 layout"
                )
            return project_launch_row(self._selection, self.admission), layout

    def prepare_atomic_loader(self):
        with self._lifecycle:
            if self._started or self._stopped:
                raise RuntimeError("Retained Project preflight is single-use")
            self._started = True
            self._verify_fixed(include_structure=True)
            return _prepare_atomic_launch(
                self,
                self._projector,
                self._startup_read,
                f"retained-{self.admission.scope.instance_id}",
                fresh=False,
            )

    def bind_atomic_tools(self, ready_owner):
        if (
            ready_owner.admission is not self.admission
            or self._tool_grants is None
        ):
            raise ValueError(
                "Retained tool binding requires the admitted Project and C214/C218 grants"
            )
        with ready_owner._lifecycle:
            publication = ready_owner.readiness
            if publication is None:
                raise RuntimeError(
                    "Retained tools require the confirmed foreground publication"
                )
            invocation = f"{uuid4().hex}/retained-C214"
            write, read, author = self._tool_grants
            adapter = self._adapter(read.opening)
            reader = adapter.open_read(f"{invocation}/read")
            (read_context,) = read.statements
            store = None

            def open_writer():
                nonlocal store
                writer_adapter = self._adapter(write.opening)
                writer = writer_adapter.open_write(f"{invocation}/write")
                (publish,) = write.statements
                store = StructureStore(
                    reader_adapter=adapter,
                    reader=reader,
                    read=read_context,
                    writer_adapter=writer_adapter,
                    writer=writer,
                    publish=require_batch(publish),
                )
                return store

            bound = settle_retained_structure(
                adapter,
                reader,
                read_context,
                invocation,
                publication.model_basis,
                open_writer,
            )
            if (
                bound.model_basis != publication.model_basis
                or not bound.structure_basis
                or ready_owner.readiness != publication
            ):
                raise RuntimeError(
                    "C214 retained Structure does not match the held publication"
                )
            if isinstance(bound, StructureCommit) and (
                store is None
                or bound.writer != store.writer
                or bound.server_instance != self.admission.server_instance
                or bound.transaction != f"{invocation}/structure"
                or not bound.commit_id
            ):
                raise RuntimeError(
                    "Expected one confirmed C214 commit for changed retained Structure"
                )
            return _bind_project_ports(
                self, ready_owner, author, self._query_grants, invocation
            )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class InstalledStartup:
    binary: Path
    image: InstanceOf[ImageBasis]
    loader: InstanceOf[OwnerCatalog]
    projector: InstanceOf[OwnerCatalog]
    model: InstanceOf[OwnerCatalog]
    structure: InstanceOf[OwnerCatalog] | None = None

    def bootstrap(
        self, adapter_for, issued: OwnerGrants, invocation, verified
    ):
        verified.recheck(self.image)
        model = self.image.model.read_bytes()
        if sha256(model).hexdigest() != verified.basis:
            raise ValueError("Installed Model bytes changed before bootstrap")
        templates = verified.document["templates"]
        if not templates or len({row["id"] for row in templates}) != len(
            templates
        ):
            raise ValueError(
                "Expected a nonempty, unique installed Template catalog"
            )
        adapter, writer = open_schema(
            adapter_for, issued, self.model, f"{invocation}/C213"
        )
        statements = [
            (
                "INSERT INTO canon.mrt_model (basis, model) VALUES (?, ?::JSON)",
                [
                    verified.basis,
                    model.decode("utf-8"),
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
            raise ValueError(
                "Packaged Studio requires at least one enabled Project"
            )
        if not self.binary.is_absolute() or not self.binary.is_file():
            raise ValueError("Expected an installed C202 binary")
        if len(
            {(s.root, s.control, s.declaration) for s in selections}
        ) != len(selections):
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
                bindings.append(
                    _RetainedProjectBinding(
                        intake, scope, lifecycle=self.structure is not None
                    )
                )
            else:
                prepare_fresh_database_directory(intake)
                bindings.append(
                    _FreshProjectBinding(
                        intake.target,
                        scope,
                        lifecycle=self.structure is not None,
                    )
                )
        config, grants = _plan_shared_startup_grants(
            tuple(bindings), resident_staging=resident_staging
        )
        grant_file = run_dir / "c202-grants.json"
        instance = config["server_instance"]
        database = SharedC202(self.binary, socket, grant_file, instance)
        if len({b.scope.instance_id for b in bindings}) != len(
            selections
        ) or len({g.storage_id for g in grants}) != len(selections):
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
        self,
        selected,
        binding,
        issued,
        config,
        socket,
        verified,
        require_database,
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
            raise TypeError(
                "Project startup grants do not match the admitted branch"
            )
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
            self.projector,
            issued.lifecycle,
            issued.query,
            issued.startup_read,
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

        def verify_fixed(*, include_structure=False):
            require_database()
            verified.recheck(self.image)
            invocation = f"retained-{uuid4().hex}"
            checked_structure = None
            if include_structure:
                if (
                    self.structure is None
                    or issued.resident is None
                    or issued.resident.lifecycle is None
                ):
                    raise ValueError(
                        "Retained atomic tools require the installed C214 catalog and reader"
                    )
                checked_structure = RetainedOwner(
                    self.structure,
                    self.structure.basis,
                    issued.resident.lifecycle[1],
                )
            read = verify_retained_basis(
                read_adapter_for,
                invocation,
                verified,
                loader=RetainedOwner(
                    self.loader, self.loader.basis, issued.loader
                ),
                projection=RetainedOwner(
                    self.projector, self.projector.basis, issued.projection
                ),
                model=RetainedOwner(
                    self.model, self.model.basis, issued.model
                ),
                structure=checked_structure,
            )
            return read, invocation

        def preflight():
            """Verify retained layout with the required Project Declaration."""
            read, invocation = verify_fixed()
            layout = verify_retained_projection_layout(
                read,
                invocation,
                self.image,
                self.projector,
                self.projector.basis,
                project_config=True,
            )
            verified.recheck(self.image)
            require_database()
            return layout

        resident = issued.resident
        if resident is None:
            return _RetainedProject(
                _RetainedAdmission(*admission_fields), preflight
            )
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
                "foreground",
                "declared-project",
                "packaged-studio",
                verified.basis,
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
            verify_fixed,
            selected,
            projection,
            self.projector,
            resident.lifecycle,
            resident.query,
            resident.startup_read,
            adapters("execute_query_batch"),
            require_database,
        )
