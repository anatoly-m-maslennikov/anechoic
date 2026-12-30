"""Bind packaged startup to each fixed Project database and installed Canon."""

import json
import os
from dataclasses import field
from functools import partial
from hashlib import sha256
from itertools import combinations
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
from ..LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import ReadContext
from ..LIBRARIES.schema_setup.schema_setup__shared import (
    OwnerCatalog,
    OwnerSetup,
    prepare_owned_schema,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._generated_layout import (
    admit_packaged_raw_publication,
    admit_raw_publication_lane,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_catchup import (
    Lane,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
    JournalReader,
    Writer,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
    ProjectionJob,
    PublishedLayout,
    prepare_packaged_atomic_projection,
    verify_retained_projection_layout,
)
from ..SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
)
from ..TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.decision_files__shared import (
    bind_canonical_tools,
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


def _admit_database_intakes(selections, run_dir, *, raw=False):
    if raw:
        for left, right in combinations(selections, 2):
            if left.control.is_relative_to(
                right.control
            ) or right.control.is_relative_to(left.control):
                raise ValueError(
                    "Enabled raw Project control roots must not overlap"
                )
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


def _prepare_atomic_launch(owner, catalog, invocation, *, fresh):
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
    return project_launch_row(
        owner._selection, owner.admission, projection=projection
    )


@dataclass(
    frozen=True,
    config=ConfigDict(
        strict=True, extra="forbid", arbitrary_types_allowed=True
    ),
)
class PreparedRawLaunch:
    row: dict
    lane: InstanceOf[Lane]
    predecessor: str | None


def _prepare_raw_launch(owner, checkpoint, invocation, *, fresh):
    config, selection = owner._projection, owner._selection
    declaration = selection.declaration
    verify_project_declaration(selection.root, selection.control, declaration)
    body = ReadContext(roots=[str(declaration)], limits={}).read(declaration)
    if body is None or sha256(body).hexdigest() != selection.manifest_sha256:
        raise ValueError(
            "Admitted Project Declaration changed before raw publication"
        )
    read_adapter = owner._adapter(checkpoint.opening)
    read_handle = read_adapter.open_read(invocation + "/checkpoint-preflight")
    (read_grant,) = checkpoint.statements
    result = read_adapter.read_sql(
        read_handle,
        invocation + "/checkpoint-predecessor",
        "SELECT generation FROM anechoic_loader.stg_ops_load_attempts WHERE status='done' AND retained ORDER BY generation_no DESC LIMIT 1",
        context=read_grant,
    )["data"]["rows"]
    previous = None
    if result:
        ((previous,),) = result
        if fresh or not isinstance(previous, str) or not previous:
            raise ValueError("Invalid raw staging predecessor")
    ro, rw = (
        owner._adapter(config.read_open),
        owner._adapter(config.write_open),
    )
    reader = ro.open_read(invocation + "/open-ro")
    writer = rw.open_write(invocation + "/open-rw")
    lane = admit_raw_publication_lane(
        config.image,
        owner._projector,
        Writer(
            rw, writer, config.publish, JournalReader(ro, reader, config.read)
        ),
        invocation=invocation,
        project_root=str(selection.root),
        declaration=str(declaration),
        declaration_sha256=selection.manifest_sha256,
        install_layout=fresh,
    )
    return PreparedRawLaunch(
        project_launch_row(
            selection,
            owner.admission,
            checkpoint=checkpoint,
            probe_local_versions=True,
        ),
        lane,
        previous,
    )


def _bind_project_ports(owner, resident, query):
    if resident.admission is not owner.admission:
        raise ValueError("Tool binding does not match the admitted Project")
    if query is None:
        raise RuntimeError("Expected the issued C221 read grant")
    lifecycle = bind_canonical_tools(
        owner._selection, resident, owner._projection.image
    )
    query_adapter = owner._adapter(query.opening)
    query_handle = query_adapter.open_read(f"{uuid4().hex}/C221")
    (read_query,) = query.statements
    query_reader = BoundReadAdapter(query_adapter, query_handle, read_query)
    return ProjectToolPorts(lifecycle, QueryPort(resident, query_reader.read))


class PackagedProject(ProjectDatabaseSetup[BoundProjectAdmission]):
    def __init__(
        self,
        admission,
        projection,
        selected,
        projector,
        query,
        require_database,
        checkpoint=None,
    ):
        projection.verify(admission)
        super().__init__(admission, raw_publication=checkpoint is not None)
        self._projection = projection
        self._selection = selected
        self._projector = projector
        self._query_grants = query
        self._require_database = require_database
        self._checkpoint_grants = checkpoint

    def _alive(self):
        self._require_database()

    @property
    def readiness(self) -> None:
        """The preflight owner has not run foreground operations."""
        return None

    def stop(self) -> None:
        with self._lifecycle:
            self._stopped = True

    def prepare_resident_loader(self) -> tuple[dict[str, object], None]:
        """Settle fresh schema and Model before the external loader opens a writer."""
        with self._lifecycle:
            if self._checkpoint_grants is not None:
                raise ValueError(
                    "Raw publication requires the separate C217 handoff"
                )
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
            self._prepare_resident_database()
            try:
                if self._checkpoint_grants is not None:
                    return _prepare_raw_launch(
                        self,
                        self._checkpoint_grants,
                        f"cold-{self.admission.scope.instance_id}",
                        fresh=True,
                    )
                return _prepare_atomic_launch(
                    self,
                    self._projector,
                    f"cold-{self.admission.scope.instance_id}",
                    fresh=True,
                )
            except DatabaseOutcomeUnknown as error:
                self.uncertain = True
                raise StartupUncertain(
                    "C217 layout outcome unknown; no replay"
                ) from error

    def bind_atomic_tools(self, resident):
        return _bind_project_ports(self, resident, self._query_grants)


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
        query,
        adapter_for,
        alive,
        checkpoint=None,
    ):
        super().__init__(admission, verify)
        projection.verify(admission)
        self._selection = selected
        self._projection = projection
        self._projector = projector
        self._verify_fixed = verify_fixed
        self._query_grants = query
        self._adapter = adapter_for
        self._alive = alive
        self._checkpoint_grants = checkpoint

    def prepare_resident_loader(
        self,
    ) -> tuple[dict[str, object], PublishedLayout]:
        with self._lifecycle:
            if self._checkpoint_grants is not None:
                raise ValueError(
                    "Raw publication requires the separate C217 handoff"
                )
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
            self._verify_fixed()
            if self._checkpoint_grants is not None:
                return _prepare_raw_launch(
                    self,
                    self._checkpoint_grants,
                    f"retained-{self.admission.scope.instance_id}",
                    fresh=False,
                )
            return _prepare_atomic_launch(
                self,
                self._projector,
                f"retained-{self.admission.scope.instance_id}",
                fresh=False,
            )

    def bind_atomic_tools(self, resident):
        return _bind_project_ports(self, resident, self._query_grants)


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
        raw = self.loader.raw_publication
        if raw != self.projector.raw_publication or (
            raw and not resident_staging
        ):
            raise ValueError(
                "Raw publication requires paired C211/C217 catalogs and resident admission"
            )
        if raw:
            admit_packaged_raw_publication(self.image)
        intakes = _admit_database_intakes(selections, run_dir, raw=raw)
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
                        raw_staging=raw,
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
            self.projector,
            issued.query,
            require_database,
            checkpoint=issued.checkpoint_read,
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

        def verify_fixed():
            require_database()
            verified.recheck(self.image)
            invocation = f"retained-{uuid4().hex}"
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
            resident.query,
            adapters("execute_query_batch"),
            require_database,
            checkpoint=issued.loader if self.loader.raw_publication else None,
        )
