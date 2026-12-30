"""Prepare or verify C217's layout from the paired C213 artifact."""

import json
from hashlib import sha256

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    DatabaseOutcomeUnknown,
)

from ..PROJECT_MODEL_C213.committed_basis import verify_committed_basis
from ..PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (
    RECEIPT,
)
from ..PROJECT_MODEL_C213.projection_artifacts.projection_layout__shared import (
    RAW_PROGRAM_FILENAME,
    CheckedProjectionProgram,
    require_projection_layout,
    require_projection_program,
    require_raw_publication_program,
)
from ._catalog import layout_guard, reflect_layout, verify_layout
from ._raw_catchup import Lane
from ._raw_publication import Writer

MODEL_ROWS = """
WITH installed AS (
  SELECT
    coalesce((SELECT to_json(list(to_json(m) ORDER BY to_json(m)::VARCHAR))
              FROM canon.mrt_model m), '[]'::JSON)::VARCHAR AS models,
    coalesce((SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR))
              FROM canon.mrt_resolved_templates t), '[]'::JSON)::VARCHAR AS templates
), expected AS (SELECT ?::BOOLEAN AS guarded, ?::VARCHAR AS model_pin, ?::VARCHAR AS template_pin)
SELECT CASE WHEN NOT guarded THEN models END,
       CASE WHEN NOT guarded THEN templates END,
       CASE WHEN NOT guarded OR (models = model_pin AND templates = template_pin) THEN true
            ELSE error('C217 Model or Templates changed before layout install') END
FROM installed CROSS JOIN expected
"""


_INSTALLED = """
SELECT
  coalesce((SELECT to_json(list(to_json(m) ORDER BY to_json(m)::VARCHAR))
            FROM canon.mrt_model m), '[]'::JSON)::VARCHAR AS models,
  coalesce((SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR))
            FROM canon.mrt_resolved_templates t), '[]'::JSON)::VARCHAR AS templates,
  (SELECT sql FROM duckdb_tables() WHERE database_name=current_database()
   AND schema_name='atom_processor' AND table_name='mrt_atoms') AS atoms,
  (SELECT sql FROM duckdb_views() WHERE database_name=current_database()
   AND schema_name='atom_processor' AND view_name='mrt_current_hashes') AS hashes
"""


def _layout_document(raw):
    try:
        document = json.loads(raw)
        return document["basis"]["model_sha256"], document["layout"]
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("Invalid C217 layout document") from error


def _verify_installed_basis(model, basis, model_rows, template_rows):
    model_bytes = model.read_bytes()
    if sha256(model_bytes).hexdigest() != basis:
        raise ValueError("C217 Model changed after artifact verification")
    try:
        document = json.loads(model_bytes)
        models = json.loads(model_rows)
        templates = json.loads(template_rows)
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid C217 Model or Template snapshot") from error
    verify_committed_basis(basis, document, models, templates)


def _paired_layout(
    raw,
    artifact_digest,
    model,
    package,
    lean_version,
    *,
    model_rows,
    template_rows,
    parsed_atoms_ddl,
):
    ddl = require_projection_layout(
        raw,
        artifact_digest,
        model,
        package,
        lean_version,
        project_config=True,
    )
    basis, _ = _layout_document(raw)
    _verify_installed_basis(model, basis, model_rows, template_rows)
    return ddl, reflect_layout(
        ddl["definition"], ddl["view"], parsed_atoms_ddl
    )


def cold_layout_plan(
    raw,
    artifact_digest,
    model,
    package,
    lean_version,
    *,
    model_rows,
    template_rows,
    parsed_atoms_ddl,
):
    """Return unexecuted DDL and its reflected layout, not a commit receipt."""
    ddl, expected = _paired_layout(
        raw,
        artifact_digest,
        model,
        package,
        lean_version,
        model_rows=model_rows,
        template_rows=template_rows,
        parsed_atoms_ddl=parsed_atoms_ddl,
    )
    statements = [
        (MODEL_ROWS, [True, model_rows, template_rows]),
        layout_guard(None),
        (ddl["definition"], []),
        (ddl["view"], []),
        layout_guard(expected),
    ]
    return expected, statements


def verify_generated_retained_layout(
    raw,
    artifact_digest,
    model,
    package,
    lean_version,
    *,
    model_rows,
    template_rows,
    parsed_atoms_ddl,
    observed_layout,
):
    """Check an existing layout only; never rebuild, reconcile or infer readiness."""
    _, expected = _paired_layout(
        raw,
        artifact_digest,
        model,
        package,
        lean_version,
        model_rows=model_rows,
        template_rows=template_rows,
        parsed_atoms_ddl=parsed_atoms_ddl,
    )
    verify_layout(expected, observed_layout)
    return expected


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class AdmittedAtomicProjection:
    project: str
    runtime: str
    instance_id: str
    database: str
    storage_id: str
    server_instance: str
    declaration: str
    program: CheckedProjectionProgram
    guards: tuple

    def loader_grant(self):
        return self.program.loader_grant(self.guards)

    def issue(self, *, attempt, generation):
        """Issue guarded steps, not a write, commit receipt, or Ready claim."""
        return self.guards + self.program.bind(
            project_path=self.declaration,
            attempt=attempt,
            generation=generation,
        )


def admit_atomic_projection(
    raw_program,
    program_digest,
    raw_layout,
    layout_digest,
    model,
    package,
    lean_version,
    *,
    adapter,
    reader,
    context,
    invocation,
    declaration,
    parsed_atoms_ddl,
):
    """Bind verified C213 output to the installed C217 basis in one Project."""
    if reader.mode != "RO" or reader.original_component != "C217":
        raise ValueError(
            "C217 projection requires its admitted Project reader"
        )
    if not isinstance(declaration, str) or not declaration:
        raise ValueError(
            "C217 projection requires the admitted Project Declaration"
        )
    program = require_projection_program(
        raw_program,
        program_digest,
        raw_layout,
        layout_digest,
        model,
        package,
        lean_version,
    )
    guards = _installed_guards(
        raw_layout,
        model,
        program.model_digest,
        parsed_atoms_ddl,
        adapter,
        reader,
        context,
        invocation,
    )
    return AdmittedAtomicProjection(
        reader.project,
        reader.runtime,
        reader.instance_id,
        reader.database,
        reader.storage_id,
        adapter._server_instance,
        declaration,
        program,
        guards,
    )


def _installed_guards(
    raw_layout,
    model,
    model_digest,
    parsed_atoms_ddl,
    adapter,
    reader,
    context,
    invocation,
):
    _, ddl = _layout_document(raw_layout)
    installed = adapter.read_sql(
        reader, invocation, _INSTALLED, context=context
    )
    try:
        ((model_rows, template_rows, table, view),) = installed["data"]["rows"]
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Incomplete C217 installed basis snapshot") from error
    _verify_installed_basis(model, model_digest, model_rows, template_rows)
    expected = reflect_layout(ddl["definition"], ddl["view"], parsed_atoms_ddl)
    verify_layout(expected, {"rows": [(table, view)]})
    catalog_sql, catalog_parameters = layout_guard(expected)
    return (
        (MODEL_ROWS, (True, model_rows, template_rows)),
        (catalog_sql, tuple(catalog_parameters)),
    )


def _inventory_digest(inventory, name):
    matches = [
        digest
        for line in inventory
        for digest, sep, relative in [line.partition("  ")]
        if sep and relative == name
    ]
    if (
        len(matches) != 1
        or len(matches[0]) != 64
        or any(c not in "0123456789abcdef" for c in matches[0])
    ):
        raise ValueError(f"Installed package inventory does not pin {name}")
    return matches[0]


def _confirm_layout_write(
    reader, reader_adapter, writer_port, invocation, statements
):
    writer_adapter, writer, grant = writer_port
    if (
        writer.mode != "RW"
        or writer.original_component != "C217"
        or writer_adapter._server_instance != reader_adapter._server_instance
        or any(
            getattr(writer, field) != getattr(reader, field)
            for field in (
                "database",
                "storage_id",
                "project",
                "runtime",
                "instance_id",
            )
        )
    ):
        raise ValueError(
            "C217 layout writer differs from the admitted Project reader"
        )
    transaction = invocation + "/layout"
    reply = writer_adapter.write_sql(
        writer,
        transaction,
        transaction,
        statements=statements,
        batch_context=grant,
    )
    outcome = reply.get("outcome", {})
    if (
        outcome.get("settlement") != "committed"
        or outcome.get("connection_id") != writer.connection_id
        or outcome.get("transaction_id") != transaction
        or not outcome.get("commit_id")
    ):
        raise DatabaseOutcomeUnknown(
            "C217 layout installation outcome not confirmed"
        )


def _packaged_version(image):
    try:
        version = json.loads((image.package / RECEIPT).read_bytes())[
            "lean_version"
        ]
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("Invalid packaged Model build receipt") from error
    if not isinstance(version, str) or not version.strip():
        raise ValueError("Missing packaged Lean version")
    return version


def admit_packaged_raw_publication(image):
    """Read the independent C217 artifact without falling back to combined SQL."""
    root = image.model.parent
    inventory = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    return require_raw_publication_program(
        (root / RAW_PROGRAM_FILENAME).read_bytes(),
        _inventory_digest(inventory, RAW_PROGRAM_FILENAME),
        (root / "projection-layout.json").read_bytes(),
        _inventory_digest(inventory, "projection-layout.json"),
        image.model,
        image.package,
        _packaged_version(image),
    )


def admit_raw_publication_lane(
    image,
    catalog,
    writer: Writer,
    *,
    invocation,
    project_root,
    declaration,
    declaration_sha256,
    install_layout=False,
) -> Lane:
    """Admit the packaged raw program and pin the real installed Model and layout."""
    if catalog.owner != "C217":
        raise ValueError("Expected the pinned fixed C217 catalog")
    catalog.verify(catalog.basis)
    (parsed_atoms,) = (
        item
        for item in catalog.declarations
        if item.name == "atom_processor.int_parsed_atoms"
    )
    journal = writer.journal
    journal.verify(writer.connection)
    if journal.adapter._server_instance != writer.adapter._server_instance:
        raise ValueError("C217 publication ports belong to different servers")
    checked = admit_packaged_raw_publication(image)
    raw_layout = (image.model.parent / "projection-layout.json").read_bytes()
    if sha256(raw_layout).hexdigest() != checked.layout_digest:
        raise ValueError("C217 layout changed during raw admission")
    if install_layout:
        snapshot = journal.read(
            invocation + "/cold-basis", MODEL_ROWS, [False, "", ""]
        )
        try:
            ((model_rows, template_rows, _),) = snapshot["data"]["rows"]
        except (TypeError, ValueError, KeyError) as error:
            raise ValueError(
                "Incomplete C217 cold Model basis snapshot"
            ) from error
        _, statements = cold_layout_plan(
            raw_layout,
            checked.layout_digest,
            image.model,
            image.package,
            _packaged_version(image),
            model_rows=model_rows,
            template_rows=template_rows,
            parsed_atoms_ddl=parsed_atoms.sql,
        )
        _confirm_layout_write(
            journal.connection,
            journal.adapter,
            (writer.adapter, writer.connection, writer.batch),
            invocation,
            statements,
        )
    guards = _installed_guards(
        raw_layout,
        image.model,
        checked.model_digest,
        parsed_atoms.sql,
        journal.adapter,
        journal.connection,
        journal.grant,
        invocation + "/basis",
    )
    return Lane(
        writer, checked, project_root, declaration, declaration_sha256, guards
    )


def prepare_packaged_atomic_projection(
    image,
    catalog,
    *,
    adapter,
    reader,
    context,
    invocation,
    declaration,
    install_layout=None,
):
    """Cold branch installs once; retained branch only verifies, never writes."""
    root = image.model.parent
    inventory = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    raw_layout = (root / "projection-layout.json").read_bytes()
    raw_program = (root / "projection-program.json").read_bytes()
    layout_digest = _inventory_digest(inventory, "projection-layout.json")
    program_digest = _inventory_digest(inventory, "projection-program.json")
    try:
        version = json.loads((image.package / RECEIPT).read_bytes())[
            "lean_version"
        ]
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("Invalid packaged Model build receipt") from error
    if not isinstance(version, str) or not version:
        raise ValueError("Missing packaged Lean version")
    if catalog.owner != "C217":
        raise ValueError("Expected the pinned fixed C217 catalog")
    catalog.verify(catalog.basis)
    (parsed_atoms,) = (
        item
        for item in catalog.declarations
        if item.name == "atom_processor.int_parsed_atoms"
    )
    if install_layout is not None:
        require_projection_program(
            raw_program,
            program_digest,
            raw_layout,
            layout_digest,
            image.model,
            image.package,
            version,
        )
        snapshot = adapter.read_sql(
            reader,
            invocation + "/basis",
            MODEL_ROWS,
            [False, "", ""],
            context=context,
        )
        try:
            ((model_rows, template_rows, _),) = snapshot["data"]["rows"]
        except (TypeError, ValueError, KeyError) as error:
            raise ValueError(
                "Incomplete C217 cold Model basis snapshot"
            ) from error
        _, statements = cold_layout_plan(
            raw_layout,
            layout_digest,
            image.model,
            image.package,
            version,
            model_rows=model_rows,
            template_rows=template_rows,
            parsed_atoms_ddl=parsed_atoms.sql,
        )
        _confirm_layout_write(
            reader, adapter, install_layout, invocation, statements
        )
    return admit_atomic_projection(
        raw_program,
        program_digest,
        raw_layout,
        layout_digest,
        image.model,
        image.package,
        version,
        adapter=adapter,
        reader=reader,
        context=context,
        invocation=invocation + "/admit",
        declaration=declaration,
        parsed_atoms_ddl=parsed_atoms.sql,
    )
