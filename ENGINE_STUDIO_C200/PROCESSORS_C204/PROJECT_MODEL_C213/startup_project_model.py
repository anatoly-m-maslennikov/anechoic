"""Native C213 Stage 1 producer for Active EP25, separate from the generic builder.

Reuse C213's declaration query in the persisted foreground read. The row,
layout, declarations and Templates do not come from the projection reply.
SQL fragments are fixed owner constants; all inputs are parameters.
"""

import json
import re
import subprocess
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ...LIBRARIES.schema_setup.schema_setup__shared import OwnerCatalog
from ..ATOM_AND_RELATION_PROJECTION_C217._catalog import (
    PublishedLayout,
    reflect_layout,
)
from .build_projection_layout import (
    build_projection_artifacts,
    write_projection_artifacts,
)
from .committed_basis import verify_resolved_templates
from .lean_engine.model_build_receipt__shared import (
    RECEIPT,
    require_model_build,
)
from .lean_engine.project_declarations import (
    AdmittedProjectDeclaration,
    PreparedProjectDeclarations,
    SourceRevision,
    compile_prepared_project_declarations,
    prepare_project_declarations,
)
from .lean_engine.project_model_package import ENTRY, ProjectModelPackage
from .model_attempt_inputs import _pin, compiler_attempt_basis
from .model_build__shared import ModelCommit, ModelStore, decode_model
from .project_config_inputs import READ_DECLARATIONS, _decode_declarations
from .projection_artifacts.projection_layout__shared import (
    require_projection_program,
)

_ROOT = Path(__file__).resolve().parents[3]

_FOREGROUND = """
WITH foreground AS (
    SELECT CASE WHEN count(*) = 1 THEN true
      ELSE error('C213 startup foreground does not match the selected generation') END AS exact
    FROM anechoic_loader.stg_ops_load_attempts
    WHERE status='done' AND retained
      AND attempt_id=? AND generation=? AND startup_id=? AND project_id=? AND runtime_id=? AND instance_id=?
      AND database_id=? AND storage_id=? AND server_instance=? AND model_sha256=? AND artifact_sha256=?
      AND stage_transaction_id=? AND generation_no=(SELECT max(generation_no)
        FROM anechoic_loader.stg_ops_load_attempts WHERE status='done')
), captured AS (
"""
_SELECTED = """
)
SELECT roster, templates, (SELECT to_json(list(to_json(t) ORDER BY id))::VARCHAR
    FROM canon.mrt_resolved_templates t) AS template_rows
FROM captured CROSS JOIN foreground
WHERE exact AND CASE WHEN (SELECT sql FROM duckdb_views() WHERE database_name=current_database()
  AND schema_name='atom_processor' AND view_name='mrt_current_hashes') = ? THEN true
  ELSE error('C213 startup hash view does not match the checked layout') END
"""
_READ_STARTUP = _FOREGROUND + READ_DECLARATIONS + _SELECTED
_COMPARE_INPUTS = """
) SELECT CASE WHEN roster = ? AND templates = ? THEN true
ELSE error('C213 startup declarations or Templates changed') END FROM inputs
"""
_GUARD_STARTUP = "WITH inputs AS (" + _READ_STARTUP + _COMPARE_INPUTS
_START = (
    "INSERT INTO canon.ops_model_attempts(instance_id,attempt_id,processor,input_basis,status) "
    "VALUES (?,?,'model',?::JSON,'pending')"
)
_ATTEMPT = """ WHERE instance_id=? AND attempt_id=? AND processor='model'
  AND status='pending' AND input_basis::VARCHAR=?"""
_CHECK = (
    "SELECT CASE WHEN count(*)=1 THEN true ELSE error('C213 pending attempt basis changed') END "
    "FROM canon.ops_model_attempts" + _ATTEMPT
)
_RESULT_UPDATE = """
WITH completed AS (UPDATE canon.ops_model_attempts SET status='committed',updated_at=CURRENT_TIMESTAMP,
result_model_sha256=?,result_artifact_sha256=?
"""
_RESULT_CHECK = """
RETURNING attempt_id) SELECT CASE WHEN count(*)=1 THEN true
ELSE error('C213 attempt did not complete') END FROM completed
"""
_FINISH = _RESULT_UPDATE + _ATTEMPT + _RESULT_CHECK
_APPLIED = (
    "INSERT INTO canon.ops_model_applied (id,version,section,hash) VALUES (?,?,'formal_claim',sha256(?)) "
    "ON CONFLICT (id,section) DO UPDATE SET version=excluded.version,hash=excluded.hash,updated_at=now()"
)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class StartupForeground:
    """Independently admitted identity to match in the current retained C211 row."""

    attempt: str
    generation: str
    startup_id: str
    project: str
    runtime: str
    instance_id: str
    database: str
    storage_id: str
    server_instance: str
    model_sha256: str
    artifact_sha256: str

    def parameters(
        self, store: ModelStore, layout: PublishedLayout
    ) -> tuple[str, ...]:
        pins = (
            self.attempt,
            self.generation,
            self.startup_id,
            self.project,
            self.runtime,
            self.instance_id,
            self.database,
            self.storage_id,
            self.server_instance,
            self.model_sha256,
            self.artifact_sha256,
        )
        if (
            not all(isinstance(value, str) and value.strip() for value in pins)
            or not all(
                re.fullmatch(r"[0-9a-f]{64}", value) for value in pins[-2:]
            )
            or self.server_instance != store.reader_adapter._server_instance
            or any(
                getattr(self, key) != getattr(store.reader, key)
                for key in (
                    "project",
                    "runtime",
                    "instance_id",
                    "database",
                    "storage_id",
                )
            )
        ):
            raise ValueError(
                "C213 requires the exact admitted foreground on this Project DB"
            )
        return (
            *pins,
            self.attempt + "/stage",
            self.model_sha256,
            layout.table_sql,
            layout.view_sql,
        )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class StartupModelPublication:
    """Confirmed C213 settlement only; not a Runtime observation or Project Ready."""

    commit: InstanceOf[ModelCommit]
    artifact_sha256: str
    replacement: InstanceOf[ProjectModelPackage] | None

    @property
    def model_sha256(self) -> str:
        return self.commit.basis


def _commit(store: ModelStore, transaction: str, statements) -> str:
    """Use C209's correlated settlement; propagate refusal or uncertainty without another write."""
    return store.writer_adapter.write_sql(
        store.writer,
        transaction,
        transaction,
        statements=statements,
        batch_context=store.publish,
    )["outcome"]["commit_id"]


def _canonical_layout(root, model, package, foreground, catalog):
    """Verify the admitted program and compiler pin without starting Lean before pending."""
    if (package / f"{ENTRY}.olean").exists() or catalog.owner != "C217":
        raise ValueError(
            "C213 startup requires the Canonical package and C217 catalog"
        )
    catalog.verify(catalog.basis)
    (parsed_atoms,) = (
        d.sql
        for d in catalog.declarations
        if d.name == "atom_processor.int_parsed_atoms"
    )
    layout = (root / "projection-layout.json").read_bytes()
    try:
        version = json.loads((package / RECEIPT).read_bytes())["lean_version"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("Invalid C213 Canonical compiler pin") from error
    if not isinstance(version, str) or not version.strip():
        raise ValueError("Invalid C213 Canonical compiler version")
    program = require_projection_program(
        (root / "projection-program.json").read_bytes(),
        foreground.artifact_sha256,
        layout,
        sha256(layout).hexdigest(),
        model,
        package,
        version,
    )
    if program.model_digest != foreground.model_sha256:
        raise ValueError(
            "C213 Canonical Model does not match the startup basis"
        )
    try:
        checked_layout = json.loads(layout)
        definition = checked_layout["layout"]
        receipt = checked_layout["basis"]["model_build_receipt_sha256"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("Invalid checked C213 layout") from error
    reflected = reflect_layout(
        definition["definition"], definition["view"], parsed_atoms
    )
    return reflected, receipt, version


def _replacement_writes(basis, raw):
    model, templates = decode_model(raw)
    return [
        ("DELETE FROM canon.mrt_resolved_templates", []),
        ("DELETE FROM canon.mrt_model", []),
        (
            "INSERT INTO canon.mrt_model (basis,model) VALUES (?,?::JSON)",
            [basis, model],
        ),
        *(
            (
                "INSERT INTO canon.mrt_resolved_templates (id,basis,template) VALUES (?,?,?::JSON)",
                [row["id"], basis, json.dumps(row, ensure_ascii=False)],
            )
            for row in templates
        ),
    ]


def _read_config(store, foreground, invocation, layout, canonical_raw):
    """Match the persisted Model hash and verify its full Templates in the same RO snapshot."""
    read_args = foreground.parameters(store, layout)
    reply = store.reader_adapter.read_sql(
        store.reader,
        invocation + "/project-config",
        _READ_STARTUP,
        read_args,
        context=store.read,
    )["data"]
    try:
        ((roster, template_pin, template_rows),) = reply["rows"]
        verify_resolved_templates(
            foreground.model_sha256,
            json.loads(canonical_raw),
            json.loads(template_rows),
        )
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError(
            "Invalid C213 startup Model or Template snapshot"
        ) from error
    return _decode_declarations(roster), (
        _GUARD_STARTUP,
        (*read_args, roster, template_pin),
    )


def _compile_candidate(
    prepared: PreparedProjectDeclarations, root, foreground, destination
):
    version = subprocess.check_output(
        [prepared.lean, "--version"], text=True
    ).strip()
    if version != prepared.version:
        raise ValueError(
            "C213 Lean executable differs from the admitted compiler version"
        )
    with TemporaryDirectory(
        prefix="c213-startup-", dir=destination.parent
    ) as scratch:
        candidate = compile_prepared_project_declarations(
            prepared, Path(scratch) / "candidate"
        )
        pin = require_model_build(
            candidate.model, candidate.package, prepared.version
        )
        raw = candidate.model.read_bytes()
        if (
            sha256(raw).hexdigest() != candidate.basis
            or pin["model_json_sha256"] != candidate.basis
        ):
            raise ValueError(
                "C213 compiler output does not match the checked Model package"
            )
        if candidate.basis == foreground.model_sha256:
            return (
                candidate.basis,
                foreground.artifact_sha256,
                prepared.receipt_sha256,
                None,
                [],
            )
        layout, program, raw_program = build_projection_artifacts(
            _ROOT,
            prepared.lean,
            candidate.model,
            candidate.package,
            root / "formal-package",
            root / "rule-package",
            effective=True,
        )
        artifact = sha256(program).hexdigest()
        checked = require_projection_program(
            program,
            artifact,
            layout,
            sha256(layout).hexdigest(),
            candidate.model,
            candidate.package,
            prepared.version,
        )
        if (
            artifact == foreground.artifact_sha256
            or checked.model_digest != candidate.basis
            or require_model_build(
                candidate.model, candidate.package, prepared.version
            )
            != pin
        ):
            raise ValueError(
                "C213 replacement artifact does not match the checked Model"
            )
        writes = _replacement_writes(candidate.basis, raw)
        write_projection_artifacts(
            candidate.model.parent, layout, program, raw_program
        )
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        candidate.model.parent.rename(destination)
        replacement = ProjectModelPackage(
            destination / "model.json",
            destination / "package",
            candidate.basis,
        )
        return (
            candidate.basis,
            artifact,
            pin["build_receipt_sha256"],
            replacement,
            writes,
        )


def publish_startup_project_model(
    store: ModelStore,
    foreground: StartupForeground,
    invocation: str,
    lean: Path,
    canonical_root: Path,
    projection_catalog: OwnerCatalog,
    modules: Mapping[SourceRevision, str],
    destination: Path,
) -> StartupModelPublication | None:
    """Settle the exact startup Model attempt under already issued C213 ports.

    The Canonical root contains the admitted Model, package and projection pair.
    `modules` names only the admitted carrier revisions; `destination` is a new,
    private candidate directory (not serving, even if the final reply is lost).
    None means a matching persisted basis with no applicable declarations.
    """
    store.verify()
    if not isinstance(invocation, str) or not invocation.strip():
        raise ValueError("C213 startup requires an exact Model attempt ID")
    root = canonical_root.resolve(strict=True)
    lean = lean.resolve(strict=True)
    model, package = root / "model.json", root / "model-package"
    layout, canonical_receipt, version = _canonical_layout(
        root, model, package, foreground, projection_catalog
    )
    canonical_raw = model.read_bytes()
    if sha256(canonical_raw).hexdigest() != foreground.model_sha256:
        raise ValueError("C213 Canonical Model changed during startup intake")
    declarations, guard = _read_config(
        store, foreground, invocation, layout, canonical_raw
    )
    if {row.source for row in declarations} != set(modules):
        raise ValueError(
            "C213 startup module roster does not match the persisted Project Config"
        )
    if not declarations:
        return None
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    prepared = prepare_project_declarations(
        lean,
        model,
        package,
        tuple(
            AdmittedProjectDeclaration(
                row.source,
                modules[row.source],
                row.template_id,
                row.viewpoint,
                row.body,
            )
            for row in declarations
        ),
        pinned_lean_version=version,
    )
    if (
        prepared.model_sha256 != foreground.model_sha256
        or prepared.receipt_sha256 != canonical_receipt
    ):
        raise ValueError("C213 compiler intake differs from the startup basis")
    compiler = compiler_attempt_basis(declarations, prepared)
    raw_basis = json.dumps(
        {
            "foreground_attempt": foreground.attempt,
            "generation": foreground.generation,
            "canonical_model": foreground.model_sha256,
            "canonical_artifact": foreground.artifact_sha256,
            "compiler": compiler,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    applied = []
    for row in declarations:
        atom_id, revision = _pin(row.source.atom_ref)
        applied.append((_APPLIED, [atom_id, revision, row.formal_declaration]))
    if len({args[0] for _, args in applied}) != len(applied):
        raise ValueError(
            "C213 startup requires one Active declaration per Atom"
        )
    attempt = (foreground.instance_id, invocation, raw_basis)
    _commit(store, invocation + "/pending", [guard, (_START, attempt)])
    basis, artifact, receipt, replacement, model_writes = _compile_candidate(
        prepared,
        root,
        foreground,
        destination,
    )
    transaction = invocation + "/model"
    writes = [
        guard,
        (_CHECK, attempt),
        *model_writes,
        *applied,
        (_FINISH, (basis, artifact, *attempt)),
    ]
    commit_id = _commit(store, transaction, writes)
    return StartupModelPublication(
        ModelCommit(
            basis,
            foreground.model_sha256,
            transaction,
            store.writer,
            foreground.server_instance,
            commit_id,
            receipt,
        ),
        artifact,
        replacement,
    )
