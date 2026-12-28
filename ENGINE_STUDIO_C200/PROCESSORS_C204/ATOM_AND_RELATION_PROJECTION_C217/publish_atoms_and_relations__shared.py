"""C217 EP28: initial native publication from one exact, retained C211 commit."""

import subprocess
from pathlib import Path

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
    DatabaseCallError,
    DatabaseNotDispatched,
    DatabaseOutcomeUnknown,
    DatabaseUnavailable,
)

from ...LIBRARIES.schema_setup.schema_setup__shared import OwnerCatalog
from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    CommitReceipt,
    StagingCommit,
)
from ..PROJECT_MODEL_C213.model_build__shared import ModelCommit
from ._catalog import (
    CATALOG,
    PublishedLayout,
    layout_guard,
    observed_layout,
    reflect_layout,
    verify_layout,
)
from ._compiler import (
    ImageBasis,
    compile_publication,
    lower_projection_layout,
)
from ._generated_layout import (
    prepare_packaged_atomic_projection as prepare_packaged_atomic_projection,
)
from ._snapshot import (
    Snapshot,
    read_snapshot,
    verify_staging_evidence,
)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class StagingSelection:
    """Exact selector on the already admitted Project DB, not a commit receipt."""

    project: str
    runtime: str
    instance_id: str
    attempt_id: str
    generation: str

    def __post_init__(self):
        if not all(value.strip() for value in vars(self).values()):
            raise ValueError("Missing committed-staging selector")


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ProjectionJob:
    job_id: str
    manifest: str
    bootstrap_version: str
    model_basis: str


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ProjectionCommit:
    job: ProjectionJob
    staged: StagingCommit
    generation: str
    database_commit: CommitReceipt
    layout: PublishedLayout | None = None

    @property
    def model_basis(self) -> str:
        return self.job.model_basis

    @property
    def staging_commit(self) -> CommitReceipt:
        return self.staged.database_commit

    @property
    def selection(self) -> StagingSelection:
        request = self.staged.request
        scope = request.scope
        return StagingSelection(
            scope.project,
            scope.runtime,
            scope.instance_id,
            request.attempt_id,
            request.generation,
        )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ProjectionBinding:
    database_path: InstanceOf[Path]
    staging_adapter: InstanceOf[C209Adapter]
    staging_writer: InstanceOf[Connection]
    confirmed_foreground: StagingCommit
    reader_adapter: InstanceOf[C209Adapter]
    reader: InstanceOf[Connection]
    writer_adapter: InstanceOf[C209Adapter]
    writer: InstanceOf[Connection]
    read_context: InstanceOf[AdmissionContext]
    batch_context: InstanceOf[BatchAdmissionContext]
    fixture_component: str
    project_declaration: str | None = None
    prior_publication: ProjectionCommit | None = None
    canon_model_commit: ModelCommit | None = None

    def verify(self, staged):
        if staged != self.confirmed_foreground:
            raise ValueError(
                "Projection requires the owner-held foreground C211 receipt"
            )
        members = (
            (self.staging_adapter, self.staging_writer, "RW", "C211"),
            (self.reader_adapter, self.reader, "RO", "C217"),
            (self.writer_adapter, self.writer, "RW", "C217"),
        )
        request = staged.request
        if (
            self.project_declaration is not None
            and self.project_declaration not in request.covered_paths
        ):
            raise ValueError(
                "Project Declaration is not part of the confirmed staging coverage"
            )
        if (
            not self.database_path.is_absolute()
            or not self.fixture_component.strip()
        ):
            raise ValueError(
                "Projection requires the selected database and pinned Component"
            )
        server, storage = (
            self.writer_adapter._server_instance,
            (self.writer.database, self.writer.storage_id),
        )
        for adapter, connection, mode, owner in members:
            adapter._check_handle(connection, mode)
            if (
                connection.original_component != owner
                or adapter._server_instance != server
                or (connection.database, connection.storage_id) != storage
                or adapter._context.target
                != self.writer_adapter._context.target
                or any(
                    getattr(connection, key) != getattr(request.scope, key)
                    for key in ("project", "runtime", "instance_id")
                )
            ):
                raise ValueError(
                    "Projection requires separately issued handles on the same scoped database"
                )
        if (
            len({connection.connection_id for _, connection, _, _ in members})
            != 3
        ):
            raise ValueError(
                "Projection requires the exact foreground C211 receipt"
            )
        verify_staging_evidence(
            request.attempt_id,
            issued_writer_id=self.staging_writer.connection_id,
            database_commit=vars(staged.database_commit),
            confirmed_effects=tuple(
                vars(effect) for effect in staged.confirmed_effects
            ),
        )
        self.reader_adapter._execute_context(self.read_context)
        self.writer_adapter._execute_batch_context(self.batch_context)
        if (
            self.read_context.operation != "read_sql"
            or self.batch_context.operation != "publish_atoms_and_relations"
        ):
            raise ValueError(
                "Projection requires its separate read and internal publication grants"
            )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ProjectionReply:
    result: ProjectionCommit | None = None
    error: str | None = None
    is_unknown: bool = False
    failed_statement: int | None = None

    def __post_init__(self):
        if (self.result is None) == (self.error is None) or (
            self.is_unknown and self.result is not None
        ):
            raise ValueError(
                "Projection reply must report one commit or failure"
            )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class IssuedStageWriter:
    """Identity from C201's independent admission, never from a stage reply."""

    connection_id: str
    database_path: InstanceOf[Path]
    storage_id: str
    server_instance: str


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class WireProjectionBinding:
    """C217 authority only. C201 already correlated coverage and foreground phase."""

    database_path: InstanceOf[Path]
    reader_adapter: InstanceOf[C209Adapter]
    reader: InstanceOf[Connection]
    writer_adapter: InstanceOf[C209Adapter]
    writer: InstanceOf[Connection]
    read_context: InstanceOf[AdmissionContext]
    batch_context: InstanceOf[BatchAdmissionContext]
    fixture_component: str
    project_declaration: str | None = None

    def verify(
        self, selection: StagingSelection, issued_writer: IssuedStageWriter
    ):
        if (
            not self.database_path.is_absolute()
            or not self.fixture_component.strip()
            or self.database_path != issued_writer.database_path
            or self.writer.storage_id != issued_writer.storage_id
            or self.writer_adapter._server_instance
            != issued_writer.server_instance
        ):
            raise ValueError(
                "Projection requires the independently admitted database and C211 writer"
            )
        self._verify_handle(self.reader_adapter, self.reader, "RO", selection)
        self._verify_handle(self.writer_adapter, self.writer, "RW", selection)
        if (
            len(
                {
                    issued_writer.connection_id,
                    self.reader.connection_id,
                    self.writer.connection_id,
                }
            )
            != 3
        ):
            raise ValueError(
                "Projection requires distinct C211 and C217 connection IDs"
            )
        self.reader_adapter._execute_context(self.read_context)
        self.writer_adapter._execute_batch_context(self.batch_context)
        if (
            self.read_context.operation != "read_sql"
            or self.batch_context.operation != "publish_atoms_and_relations"
        ):
            raise ValueError(
                "Projection requires its separate read and internal publication grants"
            )

    def _verify_handle(self, adapter, connection, mode, selection):
        adapter._check_handle(connection, mode)
        if (
            connection.original_component != "C217"
            or adapter._server_instance != self.writer_adapter._server_instance
            or connection.database != self.writer.database
            or connection.storage_id != self.writer.storage_id
            or adapter._context.target != self.writer_adapter._context.target
            or any(
                getattr(connection, key) != getattr(selection, key)
                for key in ("project", "runtime", "instance_id")
            )
        ):
            raise ValueError(
                "Projection requires separately issued handles on the same scoped database"
            )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ProjectionReceipt:
    """C217-owned immutable wire receipt data, not a connection or grant."""

    connection_id: str
    transaction_id: str
    commit_id: str


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class WireProjectionCommit:
    job: ProjectionJob
    selection: StagingSelection
    staging_commit: ProjectionReceipt
    generation: str
    database_commit: ProjectionReceipt
    layout: PublishedLayout

    @property
    def model_basis(self) -> str:
        return self.job.model_basis


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class WireProjectionReply:
    result: WireProjectionCommit | None = None
    error: str | None = None
    is_unknown: bool = False
    failed_statement: int | None = None

    def __post_init__(self):
        if (self.result is None) == (self.error is None) or (
            self.is_unknown and self.result is not None
        ):
            raise ValueError(
                "Projection reply must report one commit or failure"
            )


def verify_retained_projection_layout(
    read,
    invocation: str,
    image: ImageBasis,
    catalog: OwnerCatalog,
    expected_catalog_basis: str,
    *,
    project_config: bool,
) -> PublishedLayout:
    """Verify only the derived outputs via the already-bound C217 RO reader.

    The caller supplies the admitted image, pinned fixed C217 catalog and the
    selected Project Declaration mode. This neither checks installed Model
    rows nor certifies a previous publication, settlement, or readiness.
    """
    if catalog.owner != "C217":
        raise ValueError(
            "Retained projection requires the pinned C217 catalog"
        )
    catalog.verify(expected_catalog_basis)
    (parsed_atoms,) = (
        row
        for row in catalog.declarations
        if row.name == "atom_processor.int_parsed_atoms"
    )
    verified = image.verify()
    ddl = lower_projection_layout(image, project_config)
    expected = reflect_layout(ddl["definition"], ddl["view"], parsed_atoms.sql)
    verified.recheck(image)
    reply = read(f"{invocation}/layout", CATALOG, [])
    verify_layout(expected, reply["data"])
    return expected


def follows_publication(binding, job, staged, prior):
    model = binding.canon_model_commit
    if model is None:
        request = staged.request
        return (
            job.model_basis == prior.job.model_basis
            and request.phase == "continuous"
            and request.previous_generation == prior.staged.request.generation
        )
    scope = ("project", "runtime", "instance_id", "database", "storage_id")
    return (
        staged == prior.staged
        and model.previous_basis == prior.job.model_basis
        and model.basis == job.model_basis
        and bool(model.commit_id.strip())
        and model.writer.original_component == "C213"
        and model.writer.mode == "RW"
        and model.server_instance == binding.writer_adapter._server_instance
        and model.transaction.endswith("/model")
        and all(
            getattr(model.writer, key) == getattr(binding.writer, key)
            for key in scope
        )
    )


def verify_generation(binding, job, staged):
    request, prior = staged.request, binding.prior_publication
    if prior is None:
        if (
            binding.canon_model_commit is not None
            or request.phase != "foreground"
            or request.previous_generation is not None
        ):
            raise ValueError(
                "Initial projection requires a foreground C211 receipt"
            )
        return
    commit = prior.database_commit
    same_project_inputs = (job.manifest, job.bootstrap_version) == (
        prior.job.manifest,
        prior.job.bootstrap_version,
    )
    if (
        not follows_publication(binding, job, staged, prior)
        or request.scope != prior.staged.request.scope
        or job.job_id == prior.job.job_id
        or not same_project_inputs
        or prior.generation != f"{prior.job.job_id}/atoms"
        or not commit.commit_id
        or commit.connection_id != binding.writer.connection_id
        or commit.transaction_id != f"{prior.job.job_id}/projection"
    ):
        raise ValueError(
            "Reconciliation requires the exact predecessor and an admitted Model basis transition"
        )


def _compile_args(binding, job, staged, snapshot, *, layout, changed_basis):
    request = staged.request
    return _publication_inputs(
        binding,
        job,
        StagingSelection(
            request.scope.project,
            request.scope.runtime,
            request.scope.instance_id,
            request.attempt_id,
            request.generation,
        ),
        staged.database_commit,
        snapshot,
        layout=layout,
        changed_basis=changed_basis,
    )


def _publication_inputs(
    binding,
    job,
    selection,
    staging_commit,
    snapshot: Snapshot,
    *,
    layout,
    changed_basis,
):
    return {
        "project": selection.project,
        "runtime": selection.runtime,
        "instance_id": selection.instance_id,
        "database_path": str(binding.database_path),
        "server_instance": binding.writer_adapter._server_instance,
        "stage_connection": staging_commit.connection_id,
        "stage_transaction": staging_commit.transaction_id,
        "stage_commit": staging_commit.commit_id,
        "attempt": selection.attempt_id,
        "staged_generation": selection.generation,
        "model_basis": job.model_basis,
        "manifest": job.manifest,
        "bootstrap_version": job.bootstrap_version,
        "job": job.job_id,
        "component_id": binding.fixture_component,
        "project_declaration_path": binding.project_declaration,
        "prior_definition": layout.definition if layout else None,
        "changed_basis": changed_basis,
        "model_rows": snapshot.model_rows,
        "template_rows": snapshot.template_rows,
        "candidates": snapshot.candidates,
    }


def _verify_job(job):
    if not all(
        isinstance(value, str) and value.strip()
        for value in vars(job).values()
    ):
        raise ValueError("Missing projection job or bootstrap pin")
    if "/" in job.job_id or "\\" in job.job_id:
        raise ValueError("Invalid projection job ID")


def _plan_publication(binding, job, staged, image):
    _verify_job(job)
    binding.verify(staged)
    verify_generation(binding, job, staged)
    verified = image.verify()
    if job.model_basis != verified.basis:
        raise ValueError(
            "Projection Model basis does not match the verified image"
        )
    model = binding.canon_model_commit
    if (
        model is not None
        and model.previous_basis != model.basis
        and model.package_receipt != verified.package_receipt
    ):
        raise ValueError(
            "Projection validator does not match the confirmed C213 package receipt"
        )
    request = staged.request
    snapshot = read_snapshot(
        binding.reader_adapter,
        binding.reader,
        binding.read_context,
        f"{job.job_id}/basis",
        StagingSelection(
            request.scope.project,
            request.scope.runtime,
            request.scope.instance_id,
            request.attempt_id,
            request.generation,
        ),
        verified,
    )
    prior = binding.prior_publication
    layout = prior.layout if prior else None
    if prior is not None and layout is None:
        raise ValueError(
            "Reconciliation requires the confirmed predecessor layout"
        )
    plan = compile_publication(
        image,
        _compile_args(
            binding,
            job,
            staged,
            snapshot,
            layout=layout,
            changed_basis=prior is not None
            and prior.job.model_basis != job.model_basis,
        ),
    )
    verified.recheck(image)
    return plan, layout


def _guarded_publication_statements(plan, layout: PublishedLayout | None):
    """Guard the write using the layout, not a receipt.

    Decide write-mode admission before lowering or entering the batch.
    """
    return [
        layout_guard(layout),
        *((item["sql"], item["parameters"]) for item in plan["statements"]),
        (CATALOG, []),
    ]


def publish_atoms_and_relations(
    binding: ProjectionBinding,
    job: ProjectionJob,
    staged: StagingCommit,
    image: ImageBasis,
) -> ProjectionReply:
    try:
        plan, layout = _plan_publication(binding, job, staged, image)
    except subprocess.CalledProcessError as err:
        return ProjectionReply(
            error=err.stderr.strip()
            or "C213 validation or SQL lowering refused"
        )
    except (
        DatabaseCallError,
        DatabaseNotDispatched,
        DatabaseUnavailable,
        OSError,
        ValueError,
    ) as err:
        return ProjectionReply(error=str(err))

    def confirm(generation, receipt, installed):
        return ProjectionCommit(
            job, staged, generation, CommitReceipt(**vars(receipt)), installed
        )

    return _settle_publication(
        binding, job, plan, layout, ProjectionReply, confirm
    )


def publish_atoms_and_relations_from_evidence(
    binding: WireProjectionBinding,
    job: ProjectionJob,
    selection: StagingSelection,
    image: ImageBasis,
    *,
    issued_writer: IssuedStageWriter,
    database_commit: object,
    confirmed_effects: object,
    retained_layout: PublishedLayout | None = None,
) -> WireProjectionReply:
    """Settle an initial foreground publication from C201-correlated EP38 data.

    The selector and writer pin come from C201's independent admission; C201
    supplies the commit and effects only after matching registration, scope,
    coverage and foreground generation. The staging receipt comes from this
    observed evidence, not from SQL. An optional retained layout must be
    verified by C217's layout check before the call. It permits same-definition
    reconciliation, not a predecessor receipt, basis transition or retry.
    """
    try:
        _verify_job(job)
        binding.verify(selection, issued_writer)
        staging_commit = ProjectionReceipt(
            **verify_staging_evidence(
                selection.attempt_id,
                issued_writer_id=issued_writer.connection_id,
                database_commit=database_commit,
                confirmed_effects=confirmed_effects,
            )
        )
        verified = image.verify()
        if job.model_basis != verified.basis:
            raise ValueError(
                "Projection Model basis does not match the verified image"
            )
        snapshot = read_snapshot(
            binding.reader_adapter,
            binding.reader,
            binding.read_context,
            f"{job.job_id}/basis",
            selection,
            verified,
        )
        if retained_layout is not None:
            verify_layout(
                retained_layout,
                {"rows": [(snapshot.table_sql, snapshot.view_sql)]},
            )
        elif snapshot.table_sql is not None or snapshot.view_sql is not None:
            raise ValueError(
                "Installed C217 outputs require a verified retained layout"
            )
        plan = compile_publication(
            image,
            _publication_inputs(
                binding,
                job,
                selection,
                staging_commit,
                snapshot,
                layout=retained_layout,
                changed_basis=False,
            ),
        )
        verified.recheck(image)
    except subprocess.CalledProcessError as err:
        return WireProjectionReply(
            error=(err.stderr or "").strip()
            or "C213 validation or SQL lowering refused"
        )
    except (
        DatabaseCallError,
        DatabaseNotDispatched,
        DatabaseUnavailable,
        OSError,
        ValueError,
    ) as err:
        return WireProjectionReply(error=str(err))

    def confirm(generation, receipt, installed):
        return WireProjectionCommit(
            job, selection, staging_commit, generation, receipt, installed
        )

    return _settle_publication(
        binding, job, plan, retained_layout, WireProjectionReply, confirm
    )


def _matches_publication_receipt(receipt, outcome, writer, transaction):
    return (
        outcome.get("settlement") == "committed"
        and receipt.connection_id == writer.connection_id
        and receipt.transaction_id == transaction
        and bool(receipt.commit_id.strip())
    )


def _settle_publication(binding, job, plan, layout, reply_type, confirm):
    transaction = f"{job.job_id}/projection"
    try:
        if (
            plan["generation"] != f"{job.job_id}/atoms"
            or not plan["statements"]
        ):
            raise ValueError(
                "C217 lowering returned an uncorrelated or empty plan"
            )
        statements = _guarded_publication_statements(plan, layout)
    except (KeyError, TypeError, ValueError) as err:
        return reply_type(error=f"Invalid C217 publication plan: {err}")
    try:
        result = binding.writer_adapter.write_sql(
            binding.writer,
            transaction,
            transaction,
            statements=statements,
            batch_context=binding.batch_context,
        )
    except DatabaseOutcomeUnknown:
        return reply_type(error="projection_outcome_unknown", is_unknown=True)
    except DatabaseCallError as err:
        return reply_type(
            error=str(err),
            failed_statement=err.reply["error"].get("statement_index"),
        )
    except (DatabaseNotDispatched, DatabaseUnavailable, ValueError) as err:
        return reply_type(error=str(err))
    try:
        outcome = result["outcome"]
        receipt = ProjectionReceipt(
            outcome["connection_id"],
            outcome["transaction_id"],
            outcome["commit_id"],
        )
        if not _matches_publication_receipt(
            receipt, outcome, binding.writer, transaction
        ):
            return reply_type(error="uncorrelated_projection", is_unknown=True)
        installed = observed_layout(plan["definition"], result["results"][-1])
        if layout is not None and layout.definition == installed.definition:
            verify_layout(layout, result["results"][-1])
    except (IndexError, KeyError, TypeError, ValueError) as err:
        return reply_type(
            error=f"Cannot confirm C217 commit and installed layout: {err}",
            is_unknown=True,
        )
    return reply_type(result=confirm(plan["generation"], receipt, installed))
