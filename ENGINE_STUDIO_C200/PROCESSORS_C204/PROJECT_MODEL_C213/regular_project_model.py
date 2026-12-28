"""C213 Project Config build and native publication on the exact admitted basis."""

import json
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path

from ..ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ProjectionBinding,
    ProjectionCommit,
)
from .build_projection_layout import (
    build_projection_artifacts,
    write_projection_artifacts,
)
from .lean_engine.model_build_receipt__shared import require_model_build
from .lean_engine.project_declarations import (
    AdmittedProjectDeclaration,
    SourceRevision,
    compile_prepared_project_declarations,
    prepare_project_declarations,
)
from .lean_engine.project_model_package import ProjectModelPackage
from .model_attempt_inputs import compiler_attempt_basis
from .model_build__shared import ModelCommit, ModelStore, decode_model
from .project_config_inputs import read_project_config

_START_ATTEMPT = (
    "INSERT INTO canon.ops_model_attempts(instance_id,attempt_id,processor,input_basis,status) "
    "VALUES (?,?,'model',?::JSON,'pending')"
)
_CHECK_ATTEMPT = (
    "SELECT CASE WHEN count(*)=1 THEN true ELSE error('C213 pending attempt basis changed') END "
    "FROM canon.ops_model_attempts WHERE instance_id=? AND attempt_id=? AND processor='model' "
    "AND status='pending' AND input_basis::VARCHAR=?"
)
_COMPLETE_ATTEMPT = (
    "WITH completed AS (UPDATE canon.ops_model_attempts SET status='committed',updated_at=CURRENT_TIMESTAMP "
    "WHERE instance_id=? AND attempt_id=? AND processor='model' "
    "AND status='pending' AND input_basis::VARCHAR=? RETURNING attempt_id) "
    "SELECT CASE WHEN count(*)=1 THEN true ELSE error('C213 attempt did not complete') END FROM completed"
)


def _commit(store, transaction, writes):
    return store.writer_adapter.write_sql(
        store.writer,
        transaction,
        transaction,
        statements=writes,
        batch_context=store.publish,
    )["outcome"]["commit_id"]


def publish_project_model(
    store: ModelStore,
    binding: ProjectionBinding,
    publication: ProjectionCommit,
    invocation: str,
    lean: Path,
    canonical_model: Path,
    canonical_package: Path,
    modules: Mapping[SourceRevision, str],
    destination: Path,
    *,
    formal_package: Path,
    rule_package: Path,
) -> tuple[ModelCommit, ProjectModelPackage]:
    """Record the exact attempt, then compile and publish on confirmed settlement.

    Modules are the internal Project admission's names for exact revisions;
    caller input or a filesystem search cannot supply extra declarations.
    """
    inputs = read_project_config(store, binding, publication, invocation)
    if not inputs.declarations or {
        row.source for row in inputs.declarations
    } != set(modules):
        raise ValueError(
            "Project Model module roster does not match the published Project Config"
        )
    declarations = tuple(
        AdmittedProjectDeclaration(
            row.source,
            modules[row.source],
            row.template_id,
            row.viewpoint,
            row.body,
        )
        for row in inputs.declarations
    )
    prepared = prepare_project_declarations(
        lean, canonical_model, canonical_package, declarations
    )
    input_basis = json.dumps(
        compiler_attempt_basis(inputs.declarations, prepared),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    attempt = [store.publish.instance_id, invocation, input_basis]
    _commit(
        store,
        f"{invocation}/pending",
        [
            inputs.guard(),
            (_START_ATTEMPT, attempt),
        ],
    )
    package = compile_prepared_project_declarations(prepared, destination)
    pin = require_model_build(package.model, package.package, prepared.version)
    raw = package.model.read_bytes()
    if (
        sha256(raw).hexdigest() != package.basis
        or pin["model_json_sha256"] != package.basis
    ):
        raise ValueError(
            "Effective package does not match the checked C213 output"
        )
    model, templates = decode_model(raw)
    artifacts = build_projection_artifacts(
        Path(__file__).resolve().parents[3],
        lean,
        package.model,
        package.package,
        formal_package,
        rule_package,
        effective=True,
    )
    write_projection_artifacts(package.model.parent, *artifacts)
    writes = [
        inputs.guard(),
        (_CHECK_ATTEMPT, attempt),
        ("DELETE FROM canon.mrt_resolved_templates", []),
        ("DELETE FROM canon.mrt_model", []),
        ("DELETE FROM canon.ops_model_applied", []),
        (
            "INSERT INTO canon.mrt_model (basis,model) VALUES (?,?::JSON)",
            [package.basis, model],
        ),
    ]
    writes.extend(
        (
            "INSERT INTO canon.mrt_resolved_templates (id,basis,template) VALUES (?,?,?::JSON)",
            [row["id"], package.basis, json.dumps(row, ensure_ascii=False)],
        )
        for row in templates
    )
    for row in inputs.declarations:
        atom_id, version = row.source.atom_ref.rsplit("@", 1)
        writes.append(
            (
                "INSERT INTO canon.ops_model_applied (id,version,section,hash) VALUES (?,?,'formal_claim',sha256(?))",
                [atom_id, int(version), row.formal_declaration],
            )
        )
    writes.append((_COMPLETE_ATTEMPT, attempt))
    transaction = f"{invocation}/model"
    commit_id = _commit(store, transaction, writes)
    commit = ModelCommit(
        package.basis,
        inputs.basis,
        transaction,
        store.writer,
        store.writer_adapter._server_instance,
        commit_id,
        pin["build_receipt_sha256"],
    )
    return commit, package
