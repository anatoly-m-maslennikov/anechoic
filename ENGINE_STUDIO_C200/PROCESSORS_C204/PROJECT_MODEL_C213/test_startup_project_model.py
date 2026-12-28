"""EP25 parity against real C202, Active DDL, generated C217 SQL and the C213 compiler.

Run with C213_TEST_IMAGE set to a verified host Canonical package containing the
Lean and C202 executables (or set C213_TEST_LEAN and C213_TEST_C202 separately).
Use pytest --import-mode=importlib from the repository root.
"""

import json
import os
import secrets
import subprocess
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

import pytest
from pydantic import BaseModel, Field

from ...LIBRARIES.carrier_read__shared import carrier_json_parts
from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    DatabaseCallError,
    DatabaseOutcomeUnknown,
)
from ...LIBRARIES.schema_setup.declarations import owner_catalog
from ...LIBRARIES.schema_setup.schema_setup__shared import (
    OwnerSetup,
    prepare_owned_schema,
)
from . import startup_project_model as owner
from .lean_engine.check_project_model_package import DECLARATION
from .lean_engine.model_build_receipt__shared import RECEIPT
from .lean_engine.project_model_package import ProjectModelPackage
from .model_build__shared import ModelStore
from .projection_artifacts.projection_layout__shared import (
    require_projection_program,
)

_ROOT = Path(__file__).resolve().parents[3]
_ATOMS = _ROOT / "_anechoic_anechoic/ENGINE_STUDIO_C200"
_CONFIG = Path(
    "/fixture/AN-PC-1000-CONT-MODEL_DECLARATION--declare-project-axiom.md"
)
_HEADER = """---
atom_family: PROJECT_CONFIG
atom_id: AN-PC-1000
structure: {container: {component: C00}}
context: {template: model_declaration, viewpoint: ONT/CONT}
state: {status: active, version: 1}
---

"""
_MODULES = {
    owner.SourceRevision(
        str(_CONFIG), "AN-PC-1000@1"
    ): "ProjectAxiomDeclaration"
}


class _Credential(BaseModel, strict=True, extra="forbid", frozen=True):
    socket_path: Path
    instance_id: str
    component: Literal["C209"]
    token: str = Field(repr=False)
    operations: tuple[str, ...]


def _install_schema(adapter, handle, grant, *, regular_canon=False):
    catalog = owner_catalog(
        _ATOMS, grant.original_component, regular_canon=regular_canon
    )
    if regular_canon:
        assert any(
            item.atom_revision == "AN-S-5906@2"
            for item in catalog.declarations
        )
    prepare_owned_schema(
        OwnerSetup(adapter, handle, grant, catalog, catalog.basis),
        f"{catalog.owner}/schema",
    )


def _batch_writer(adapter, handle, grant):
    def write(statements, transaction=None):
        tx = transaction or uuid4().hex
        return adapter.write_sql(
            handle, tx, tx, statements=statements, batch_context=grant
        )

    return write


def _seed_canonical(writer, canonical):
    raw = canonical.read_bytes()
    basis = sha256(raw).hexdigest()
    templates = json.loads(raw)["templates"]
    writer(
        [
            (
                "INSERT INTO canon.mrt_model (basis, model) VALUES (?, ?::JSON)",
                [basis, raw.decode()],
            ),
            *(
                (
                    "INSERT INTO canon.mrt_resolved_templates (id, basis, template) VALUES (?, ?, ?::JSON)",
                    [row["id"], basis, json.dumps(row, ensure_ascii=False)],
                )
                for row in templates
            ),
        ],
        "C213/bootstrap",
    )


@contextmanager
def _native_c202(binary, canonical):
    """Use only disposable C202 grants for the actual C209 owner ports and seed."""
    with TemporaryDirectory(prefix="c213-startup-", dir="/tmp") as name:
        root = Path(name).resolve()
        socket, grants = root / "db.sock", root / "grants.json"
        database = str(root / "project.duckdb")
        server_instance = str(uuid4())
        credential = _Credential(
            socket_path=socket,
            instance_id=str(uuid4()),
            component="C209",
            token=secrets.token_urlsafe(32),
            operations=(
                "create_database",
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        )

        def scope(component, operation):
            return AdmissionContext(
                "c213-test-project",
                "c213-test-runtime",
                credential.instance_id,
                "project",
                "test-storage",
                "project-db",
                operation,
                f"{component}/{operation}",
                original_component=component,
            )

        def batch(component, operation):
            return BatchAdmissionContext(**vars(scope(component, operation)))

        create = scope("C201", "provision_database")
        ro, read = scope("C213", "open_read"), scope("C213", "read_sql")
        rw = scope("C213", "open_write")
        schema = batch("C213", "prepare_schema")
        bootstrap = batch("C213", "bootstrap_model")
        publish = batch("C213", "build_model")
        stage_rw = scope("C211", "open_write")
        stage_schema = batch("C211", "prepare_schema")
        stage = batch("C211", "load_anechoic")
        projection_rw = scope("C217", "open_write")
        projection_schema = batch("C217", "prepare_schema")
        projection = batch("C217", "publish_atoms_and_relations")
        bindings = (
            (ro, "RO", (read,)),
            (rw, "RW", (schema, bootstrap, publish)),
            (stage_rw, "RW", (stage_schema, stage)),
            (projection_rw, "RW", (projection_schema, projection)),
        )

        def grant(context):
            return dict(vars(context), caller="C209", bearer=credential.token)

        config = {
            "server_instance": server_instance,
            "create_database": [dict(grant(create), path=database)],
            "open_database": [
                dict(grant(opening), path=database, mode=mode)
                for opening, mode, _ in bindings
            ],
            "execute_query": [
                dict(
                    grant(execute),
                    mode=mode,
                    open_authority_ref=opening.authority_ref,
                    internal_batch=isinstance(execute, BatchAdmissionContext),
                )
                for opening, mode, operations in bindings
                for execute in operations
            ],
        }
        fd = os.open(grants, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(config, stream)

        def adapter(context):
            return C209Adapter(
                socket,
                context,
                credential=credential,
                server_instance=server_instance,
            )

        env = {
            **os.environ,
            "ANECHOIC_C202_RUNTIME_TOKEN": secrets.token_urlsafe(32),
        }
        with subprocess.Popen(
            [str(binary), "--c202", str(socket), str(grants)],
            cwd=root,
            env=env,
        ) as process:
            try:
                deadline = time.monotonic() + 8
                while not socket.exists():
                    if (
                        process.poll() is not None
                        or time.monotonic() > deadline
                    ):
                        raise RuntimeError(
                            f"C213 C202 fixture did not start: {process.poll()}"
                        )
                    time.sleep(0.03)
                adapter(create).provision_database("create")
                reader, writer = adapter(ro), adapter(rw)
                store = ModelStore(
                    reader,
                    reader.open_read("C213/read"),
                    read,
                    writer,
                    writer.open_write("C213/write"),
                    publish,
                )
                loader, projector = adapter(stage_rw), adapter(projection_rw)
                stage_handle, projection_handle = (
                    loader.open_write("stage-open"),
                    projector.open_write("layout-open"),
                )
                _install_schema(loader, stage_handle, stage_schema)
                _install_schema(
                    projector, projection_handle, projection_schema
                )
                _install_schema(
                    writer, store.writer, schema, regular_canon=True
                )
                _seed_canonical(
                    _batch_writer(writer, store.writer, bootstrap), canonical
                )
                yield (
                    root,
                    store,
                    _batch_writer(loader, stage_handle, stage),
                    _batch_writer(projector, projection_handle, projection),
                )
            finally:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=8)


@pytest.fixture
def project(request):
    """Seed the projection; EP25 must read the persisted row, not the seed reply."""
    value = os.environ.get("C213_TEST_IMAGE")
    if not value:
        pytest.skip("Set C213_TEST_IMAGE for disposable C202 startup parity")
    image = Path(value).resolve(strict=True)
    binary = Path(
        os.environ.get("C213_TEST_C202", image / "bin/anechoic-db-kernel")
    ).resolve(strict=True)
    lean = Path(
        os.environ.get("C213_TEST_LEAN", image / "lean/bin/lean")
    ).resolve(strict=True)
    canonical = image / "model.json"
    with _native_c202(binary, canonical) as (
        root,
        store,
        load,
        execute_projection,
    ):
        read = store.read
        layout_bytes = (image / "projection-layout.json").read_bytes()
        program_bytes = (image / "projection-program.json").read_bytes()
        version = json.loads((image / "model-package" / RECEIPT).read_bytes())[
            "lean_version"
        ]
        program = require_projection_program(
            program_bytes,
            sha256(program_bytes).hexdigest(),
            layout_bytes,
            sha256(layout_bytes).hexdigest(),
            canonical,
            image / "model-package",
            version,
        )
        foreground = owner.StartupForeground(
            "foreground",
            "stage-1",
            "startup",
            read.project,
            read.runtime,
            read.instance_id,
            read.database,
            read.storage_id,
            store.reader_adapter._server_instance,
            program.model_digest,
            program.artifact_digest,
        )
        layout = json.loads(layout_bytes)["layout"]
        execute_projection(
            [(layout["definition"], []), (layout["view"], [])], "layout"
        )

        project_atom = (
            _ROOT / "AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"
        )
        project_path = "/fixture/" + project_atom.name
        carriers = (
            project_atom,
            _ATOMS.parent
            / "01_TIER_1_ARCHITECTURE/AN-S-5307-SWE-COMPONENT_DECLARATION--declare-studio.md",
            _ATOMS
            / "_SWE/AN-S-5309-SWE-COMPONENT_DECLARATION--declare-db-server.md",
        )
        sources = [
            ("/fixture/" + path.name, path.read_bytes()) for path in carriers
        ]
        options = getattr(request, "param", "changed")
        if options != "empty":
            body = (
                DECLARATION
                if options != "refused"
                else DECLARATION.replace(
                    "open Anechoic.Model", "invalidCommand"
                )
            )
            sources.append((str(_CONFIG), (_HEADER + body).encode()))
        steps = [
            (
                "INSERT INTO anechoic_loader.stg_ops_load_attempts(attempt_id,status) VALUES (?,'started')",
                [foreground.attempt],
            )
        ]
        for path, raw in sources:
            header, content = carrier_json_parts(raw, Path(path))
            steps.append(
                (
                    "INSERT INTO anechoic_loader.stg_atoms VALUES (?,1,NULL,?,?::JSON,?::JSON)",
                    [
                        path,
                        Path(path).name,
                        json.dumps(header),
                        json.dumps(content),
                    ],
                )
            )
        steps.append(
            (
                "CREATE TEMP TABLE c211_attempt_generation AS SELECT 1 AS number",
                [],
            )
        )
        steps.extend(
            (sql, list(parameters))
            for sql, parameters in program.bind(
                project_path=project_path,
                attempt=foreground.attempt,
                generation=foreground.generation,
            )
        )
        if options != "missing":
            steps.append(
                (
                    (
                        "UPDATE anechoic_loader.stg_ops_load_attempts SET status='done',retained=true,generation_no=1,"
                        "generation=?,startup_id=?,project_id=?,runtime_id=?,instance_id=?,database_id=?,storage_id=?,"
                        "server_instance=?,model_sha256=?,artifact_sha256=?,stage_transaction_id=? WHERE attempt_id=?"
                    ),
                    [
                        foreground.generation,
                        foreground.startup_id,
                        foreground.project,
                        foreground.runtime,
                        foreground.instance_id,
                        foreground.database,
                        foreground.storage_id,
                        foreground.server_instance,
                        foreground.model_sha256,
                        foreground.artifact_sha256,
                        foreground.attempt + "/stage",
                        foreground.attempt,
                    ],
                )
            )
        steps.append(("DROP TABLE temp.main.c211_attempt_generation", []))
        load(steps)

        def rows(sql, parameters=()):
            return store.reader_adapter.read_sql(
                store.reader, uuid4().hex, sql, parameters, context=read
            )["data"]["rows"]

        yield (
            root,
            image,
            lean,
            foreground,
            store,
            rows,
            load,
            execute_projection,
        )


def _attempts(rows):
    return rows(
        "SELECT status,input_basis::VARCHAR,result_model_sha256,result_artifact_sha256 "
        "FROM canon.ops_model_attempts WHERE attempt_id='model-job'"
    )


def _basis(rows):
    return rows(
        "SELECT basis,sha256(model::VARCHAR),"
        "(SELECT sha256(to_json(list(to_json(t) ORDER BY id))::VARCHAR) FROM canon.mrt_resolved_templates t) "
        "FROM canon.mrt_model"
    )


def _stage(rows):
    return rows(
        "SELECT to_json(a)::VARCHAR FROM anechoic_loader.stg_ops_load_attempts a ORDER BY attempt_id"
    ), rows(
        "SELECT to_json(s)::VARCHAR FROM anechoic_loader.stg_atoms s ORDER BY filepath"
    )


def _build(project, *, modules=_MODULES):
    root, image, lean, foreground, store, *_ = project
    return owner.publish_startup_project_model(
        store,
        foreground,
        "model-job",
        lean,
        image,
        owner_catalog(_ATOMS, "C217"),
        modules,
        root / "candidate",
    )


def _observe_compiler(project, prepared):
    _, _, _, foreground, _, rows, *_ = project
    [(status, raw, model, artifact)] = _attempts(rows)
    assert (status, model, artifact) == ("pending", None, None)
    basis = json.loads(raw)
    compiler = basis.pop("compiler")
    assert basis == {
        "foreground_attempt": foreground.attempt,
        "generation": foreground.generation,
        "canonical_model": foreground.model_sha256,
        "canonical_artifact": foreground.artifact_sha256,
    }
    assert compiler["compiler_request_sha256"] == prepared.request_sha256
    assert (
        compiler["canonical_build_receipt_sha256"] == prepared.receipt_sha256
    )
    [decl] = compiler["selected_modules"]
    assert decl == {
        "source": {"path": str(_CONFIG), "atom_ref": "AN-PC-1000@1"},
        "module_name": "ProjectAxiomDeclaration",
        "template_id": "model_declaration",
        "viewpoint": "ONT/CONT",
    }
    [[formal]] = rows(
        'SELECT "Content.Formal Declaration" FROM atom_processor.mrt_atoms WHERE "Header.Carrier.File.path"=?',
        [str(_CONFIG)],
    )
    assert compiler["selected_formal_blocks"] == [
        {
            "atom_id": "AN-PC-1000",
            "block_type": "Formal Declaration",
            "bytes": formal,
        },
    ]
    assert compiler["selected_atoms"] == [
        {"atom_id": "AN-PC-1000", "version": 1}
    ]
    return raw, sha256(formal.encode()).hexdigest()


def _checked_retained(prepared, _destination):
    """Cover equality with verified Canonical bytes: the exporter requires a new AtomTemplate per module."""
    return ProjectModelPackage(
        prepared.model, prepared.package, prepared.model_sha256
    )


def _invalid_settlement_digest(statements):
    """Make the Active result constraint refuse after the replacement and applied SQL run."""
    sql, (model, _artifact, *attempt) = statements[-1]
    return [*statements[:-1], (sql, (model, "invalid", *attempt))]


@pytest.mark.parametrize(
    "outcome", ["retained", "changed", "changed-rollback"]
)
def test_settlement(project, outcome, monkeypatch):
    changed = outcome != "retained"
    root, _, _, foreground, store, rows, *_ = project
    prior, staged = _basis(rows), _stage(rows)
    compile_declarations = (
        owner.compile_prepared_project_declarations
        if changed
        else _checked_retained
    )
    seen = []
    submitted = []
    write = store.writer_adapter.write_sql

    def compile_selected(prepared, destination):
        seen.append(_observe_compiler(project, prepared))
        return compile_declarations(prepared, destination)

    def capture(handle, invocation, transaction, **kwargs):
        statements = kwargs["statements"]
        submitted.append((invocation, statements))
        if outcome == "changed-rollback" and transaction.endswith("/model"):
            kwargs["statements"] = _invalid_settlement_digest(statements)
        return write(handle, invocation, transaction, **kwargs)

    def forbid_replacement(*_args, **_kwargs):
        pytest.fail("Retained Model must not generate replacement artifacts")

    monkeypatch.setattr(
        owner, "compile_prepared_project_declarations", compile_selected
    )
    monkeypatch.setattr(store.writer_adapter, "write_sql", capture)
    if not changed:
        monkeypatch.setattr(
            owner, "build_projection_artifacts", forbid_replacement
        )
    if outcome == "changed-rollback":
        with pytest.raises(DatabaseCallError) as failure:
            _build(project)
        [[status, basis, model, artifact]] = _attempts(rows)
        assert [status, basis, model, artifact] == [
            "pending",
            seen[0][0],
            None,
            None,
        ]
        assert failure.value.code == "transaction_aborted"
        assert (
            failure.value.reply["error"]["statement_index"]
            == len(submitted[-1][1]) - 1
        )
        assert [name for name, _ in submitted] == [
            "model-job/pending",
            "model-job/model",
        ]
        assert _basis(rows) == prior and _stage(rows) == staged
        assert rows("SELECT count(*) FROM canon.ops_model_applied") == [[0]]
        assert (root / "candidate/projection-program.json").is_file()
        return
    result = _build(project)
    assert result is not None
    [(captured, formal_sha)] = seen
    assert [name for name, _ in submitted] == [
        "model-job/pending",
        "model-job/model",
    ]
    assert submitted[0][1][0] == submitted[1][1][0]
    assert _attempts(rows) == [
        ["committed", captured, result.model_sha256, result.artifact_sha256]
    ]
    assert rows(
        "SELECT id,version,section,hash FROM canon.ops_model_applied"
    ) == [["AN-PC-1000", 1, "formal_claim", formal_sha]]
    assert _stage(rows) == staged
    assert result.commit.previous_basis == foreground.model_sha256
    assert (
        result.commit.transaction == "model-job/model"
        and result.commit.commit_id
    )
    if not changed:
        assert result.replacement is None and not (root / "candidate").exists()
        assert _basis(rows) == prior
        assert (result.model_sha256, result.artifact_sha256) == (
            foreground.model_sha256,
            foreground.artifact_sha256,
        )
        assert len(submitted[1][1]) == 4
    else:
        assert result.replacement is not None
        assert (
            result.model_sha256 != foreground.model_sha256
            and result.artifact_sha256 != foreground.artifact_sha256
        )
        assert (
            result.artifact_sha256
            == sha256(
                (root / "candidate/projection-program.json").read_bytes()
            ).hexdigest()
        )
        assert _basis(rows)[0][:2] == [result.model_sha256] * 2
        assert rows(
            "SELECT basis FROM canon.mrt_resolved_templates WHERE id='project_axiom'"
        ) == [[result.model_sha256]]
        assert rows(
            "SELECT count(*) FROM duckdb_columns() WHERE schema_name='atom_processor' AND table_name='mrt_atoms' "
            "AND column_name='Content.Project Axiom Text'"
        ) == [[0]]


@pytest.mark.parametrize("project", ["empty", "missing"], indirect=True)
def test_exact_empty_or_missing_marker(project, request, monkeypatch):
    def deny(*_args):
        pytest.fail("Should not enter compiler")

    monkeypatch.setattr(owner, "compile_prepared_project_declarations", deny)
    rows = project[5]
    if request.node.callspec.id == "empty":
        assert _build(project, modules={}) is None
    else:
        with pytest.raises(DatabaseCallError) as failure:
            _build(project, modules={})
        assert failure.value.code == "read_failed"
    assert _attempts(rows) == []


def _assert_drift_refused(failure, rows, drift, sent):
    """Check the exact guard, attempt state and write sequence for the drift point."""
    if drift in {"newer", "layout"}:
        assert failure.code == "read_failed"
    else:
        assert failure.code == "transaction_aborted"
        assert failure.reply["error"]["statement_index"] == (
            1 if drift == "attempt" else 0
        )
    if drift in {"newer", "layout", "config-before-pending"}:
        assert _attempts(rows) == []
        assert sent == (
            ["model-job/pending"] if drift == "config-before-pending" else []
        )
    else:
        [[status, _, model, artifact]] = _attempts(rows)
        assert (status, model, artifact) == ("pending", None, None)
        assert sent == ["model-job/pending", "model-job/model"]


@pytest.mark.parametrize(
    "drift",
    [
        "newer",
        "layout",
        "config-before-pending",
        "config-at-settlement",
        "templates",
        "attempt",
    ],
)
def test_drift_refuses_without_followup(project, drift, monkeypatch):
    _, _, _, _, store, rows, load, projection = project
    prior = _basis(rows)

    def change_config():
        projection(
            [
                (
                    (
                        'UPDATE atom_processor.mrt_atoms SET "Content.Formal Declaration"=? '
                        'WHERE "Header.Carrier.File.path"=?'
                    ),
                    ["-- drift", str(_CONFIG)],
                )
            ]
        )

    if drift == "newer":
        load(
            [
                (
                    (
                        "INSERT INTO anechoic_loader.stg_ops_load_attempts(attempt_id,status,generation,generation_no) "
                        "VALUES ('newer','done','stage-2',2)"
                    ),
                    [],
                )
            ]
        )
    if drift == "layout":
        projection(
            [
                (
                    "CREATE OR REPLACE VIEW atom_processor.mrt_current_hashes AS SELECT 1 AS wrong",
                    [],
                )
            ]
        )
    write = store.writer_adapter.write_sql
    sent = []

    def submit(handle, invocation, transaction, **kwargs):
        sent.append(transaction)
        if drift == "config-before-pending":
            change_config()
        return write(handle, invocation, transaction, **kwargs)

    def compile_selected(prepared, destination):
        _observe_compiler(project, prepared)
        if drift == "config-at-settlement":
            change_config()
        elif drift == "templates":
            write(
                store.writer,
                "fixture-templates",
                "fixture-templates",
                statements=[
                    (
                        "UPDATE canon.mrt_resolved_templates SET template='{}'::JSON WHERE id='model_declaration'",
                        [],
                    ),
                ],
                batch_context=store.publish,
            )
        elif drift == "attempt":
            write(
                store.writer,
                "fixture-attempt",
                "fixture-attempt",
                statements=[
                    (
                        "UPDATE canon.ops_model_attempts SET input_basis='{}'::JSON WHERE attempt_id='model-job'",
                        [],
                    ),
                ],
                batch_context=store.publish,
            )
        else:
            pytest.fail("Precompile drift authorized compilation")
        return _checked_retained(prepared, destination)

    monkeypatch.setattr(store.writer_adapter, "write_sql", submit)
    monkeypatch.setattr(
        owner, "compile_prepared_project_declarations", compile_selected
    )
    with pytest.raises(DatabaseCallError) as failure:
        _build(project)
    _assert_drift_refused(failure.value, rows, drift, sent)
    assert rows("SELECT count(*) FROM canon.ops_model_applied") == [[0]]
    assert _basis(rows)[0][:2] == prior[0][:2]


@pytest.mark.parametrize("lost", ["pending", "model"])
def test_unknown_does_not_replay(project, lost, monkeypatch):
    store, rows = project[4:6]
    write = store.writer_adapter.write_sql
    sent, compiled = [], []
    check_output = owner.subprocess.check_output

    def check_compiler_version(*args, **kwargs):
        assert lost != "pending", (
            "Unconfirmed pending write must not start Lean"
        )
        return check_output(*args, **kwargs)

    def lose_reply(handle, invocation, transaction, **kwargs):
        sent.append(transaction)
        reply = write(handle, invocation, transaction, **kwargs)
        if transaction.endswith("/" + lost):
            raise DatabaseOutcomeUnknown(
                "fixture lost the exact C202 reply after dispatch"
            )
        return reply

    def compile_selected(prepared, destination):
        compiled.append(_observe_compiler(project, prepared))
        return _checked_retained(prepared, destination)

    monkeypatch.setattr(store.writer_adapter, "write_sql", lose_reply)
    monkeypatch.setattr(
        owner.subprocess, "check_output", check_compiler_version
    )
    monkeypatch.setattr(
        owner, "compile_prepared_project_declarations", compile_selected
    )
    with pytest.raises(DatabaseOutcomeUnknown):
        _build(project)
    expected = lost == "model"
    assert bool(compiled) is expected
    assert sent == [
        "model-job/pending",
        *(["model-job/model"] if expected else []),
    ]
    [[status, _, model, artifact]] = _attempts(rows)
    foreground = project[3]
    assert (status, model, artifact) == (
        ("committed", foreground.model_sha256, foreground.artifact_sha256)
        if expected
        else ("pending", None, None)
    )


@pytest.mark.parametrize("project", ["refused", "unavailable"], indirect=True)
def test_compiler_failure_leaves_pending(project, request, monkeypatch):
    rows = project[5]
    before = _basis(rows), _stage(rows)
    expected = CalledProcessError
    if request.node.callspec.id == "unavailable":

        def no_compiler(prepared, _destination):
            _observe_compiler(project, prepared)
            raise FileNotFoundError(
                "fixture compiler unavailable after pending"
            )

        monkeypatch.setattr(
            owner, "compile_prepared_project_declarations", no_compiler
        )
        expected = FileNotFoundError
    with pytest.raises(expected):
        _build(project)
    [[status, _, model, artifact]] = _attempts(rows)
    assert (status, model, artifact) == ("pending", None, None)
    assert not (project[0] / "candidate").exists()
    assert (_basis(rows), _stage(rows)) == before
    assert rows("SELECT count(*) FROM canon.ops_model_applied") == [[0]]
