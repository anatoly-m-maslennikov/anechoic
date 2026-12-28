"""Disposable C214 tests. Set C214_C202_TEST_BINARY to a native C202 binary.

The startup success fixture explicitly installs the exact proposed C217 DDL
in a fresh temporary database. It is not Active DDL, a release fixture, or a
substitute for the C217 catalog and issued startup handoff. The Active-only
case uses the same owner call without that fixture DDL and must abort.

The fixture creates only the MRT columns C214 reads and uses the Active INT
and current-hashes definitions.
"""

import json
import os
import re
import secrets
import subprocess
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from unittest.mock import patch
from uuid import uuid4

import pytest
from pydantic import BaseModel, ConfigDict, Field

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    DatabaseCallError,
    DatabaseOutcomeUnknown,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214 import (
    regular_structure as owner,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214.test_canonical_model_schema import (
    published_model,
)

ROOT = Path(__file__).resolve().parents[3]
SPEC = ROOT / "_anechoic_anechoic/ENGINE_STUDIO_C200"


def active(number):
    (path,) = SPEC.rglob(f"AN-S-{number}-*.md")
    raw = path.read_text()
    assert "\nstate:\n  status: active\n" in raw
    return raw


def proposed_ddl():
    (path,) = SPEC.rglob("DraftC217StartupRefreshCompletion.lean")
    body = path.read_text().split(
        "def startupRefreshDDL : SqlStatement :=", 1
    )[1]
    body = body.split("⟨", 1)[1].split(", []⟩", 1)[0]
    return "".join(
        json.loads(token) for token in re.findall(r'"[^"\n]*"', body)
    )


class _TestCredential(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    socket_path: Path
    instance_id: str
    component: Literal["C209"]
    token: str = Field(repr=False)
    operations: tuple[str, ...]


@contextmanager
def native_c202(binary):
    """Run C202 on a short Unix socket path with disposable C209 grants.

    An independent fixture writer simulates input drift between C214's read
    and write batch without running the C217 implementation.
    """
    with TemporaryDirectory(prefix="c214-startup-", dir="/tmp") as name:
        root = Path(name).resolve()
        socket = root / "db.sock"
        database = str(root / "project.duckdb")
        grants = root / "grants.json"
        server_instance = str(uuid4())
        credential = _TestCredential(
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

        def scope(component, operation, context_type=AdmissionContext):
            return context_type(
                "c214-test-project",
                "c214-test-runtime",
                credential.instance_id,
                "project",
                "test-storage",
                "project-db",
                operation,
                f"{component}/{operation}",
                original_component=component,
            )

        create = scope("C201", "provision_database")
        ro = scope("C214", "open_read")
        rw = scope("C214", "open_write")
        read = scope("C214", "read_sql")
        publish = scope("C214", "compileStructure", BatchAdmissionContext)
        drift_rw = scope("C217", "open_write")
        drift_write = scope("C217", "publish_atoms_and_relations")
        bindings = (
            (ro, "RO", read),
            (rw, "RW", publish),
            (drift_rw, "RW", drift_write),
        )

        def grant(context):
            return {
                **vars(context),
                "caller": "C209",
                "bearer": credential.token,
            }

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
                for opening, mode, execute in bindings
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
                            f"C202 fixture did not start: {process.poll()}"
                        )
                    time.sleep(0.03)
                adapter(create).provision_database("create")
                yield (
                    root,
                    adapter(ro),
                    read,
                    adapter(rw),
                    publish,
                    adapter(drift_rw),
                    drift_write,
                )
            finally:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=8)


MRT = """CREATE TABLE atom_processor.mrt_atoms (
    "Header.Identity.ID" VARCHAR NOT NULL,
    "Header.Carrier.File.path" VARCHAR,
    "Header.Directive.Template" VARCHAR,
    "Content.Formal Identity" VARCHAR,
    "Content.Formal Endpoints" VARCHAR,
    "Header.Revision.version" UBIGINT NOT NULL CHECK ("Header.Revision.version" > 0),
    "Header.Revision.status" VARCHAR,
    PRIMARY KEY ("Header.Identity.ID", "Header.Revision.version")
)"""


def identities():
    project = ROOT / "AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"
    endpoint = active(5360)
    component = (
        "```lean\nimport Lean\n\nopen Lean\n\ndef componentIdentity : Lean.Json := json% "
        '{"id":"C214","name":"Structure","parent":"C00","parameters":{"order":{"ordered":false}}}\n```'
    )
    return [
        (
            "AN-S-3037",
            26,
            project.name,
            "project_declaration",
            project.read_text()
            .split("## Formal Identity\n", 1)[1]
            .split("\n## ", 1)[0]
            .strip(),
        ),
        (
            "component-214",
            1,
            "structure.md",
            "component_declaration",
            component,
        ),
        (
            "AN-S-5360",
            4,
            "compileStructure.md",
            "declared_package",
            endpoint.split("## Formal Identity\n", 1)[1]
            .split("\n## ", 1)[0]
            .strip(),
        ),
    ]


@pytest.fixture
def native():
    """Populate the disposable database before opening resident C202 handles."""
    binary = os.environ.get("C214_C202_TEST_BINARY")
    if binary is None:
        pytest.skip(
            "set C214_C202_TEST_BINARY for disposable C202 startup receipts"
        )
    with native_c202(Path(binary).resolve(strict=True)) as (
        root,
        reader,
        read,
        writer,
        publish,
        projector,
        drift_write,
    ):
        import duckdb

        model = published_model()
        model["nodes"] = [
            {
                "parent": "Component.Parameters",
                "label": "Order",
                "value_constraints": {},
            }
        ]
        model["component_parameter_profiles"] = [
            {
                "ordered": False,
                "has_number": False,
                "execution": None,
                "runtime_role": None,
            }
        ]
        model_text = owner.document(model)
        basis = owner.digest(model_text)
        assert isinstance(publish, BatchAdmissionContext)
        selection = owner.StartupPublication(
            read.project,
            read.runtime,
            read.instance_id,
            read.database,
            read.storage_id,
            reader._server_instance,
            "startup",
            "original",
            "g2",
            basis,
            "a" * 64,
            basis,
            "a" * 64,
        )
        with duckdb.connect(str(root / "project.duckdb")) as db:
            db.execute(
                "CREATE SCHEMA canon; CREATE SCHEMA anechoic_loader; CREATE SCHEMA atom_processor"
            )
            db.execute(MRT)
            for atom in (
                5855,
                5880,
                5881,
                5883,
                5884,
                5886,
                5887,
                5888,
                5908,
                5909,
            ):
                db.execute(
                    active(atom).split("```sql\n", 1)[1].split("\n```", 1)[0]
                )
            db.execute(
                "INSERT INTO canon.mrt_model (basis,model) VALUES (?,?::JSON)",
                [basis, model_text],
            )
            db.execute(
                """INSERT INTO anechoic_loader.stg_ops_load_attempts
                    (status,retained,generation_no,attempt_id,generation,startup_id,project_id,runtime_id,
                    instance_id,database_id,storage_id,server_instance,model_sha256,artifact_sha256,stage_transaction_id)
                    VALUES ('done',true,2,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    selection.foreground_attempt,
                    selection.generation,
                    selection.startup_id,
                    selection.project,
                    selection.runtime,
                    selection.instance_id,
                    selection.database,
                    selection.storage_id,
                    selection.server_instance,
                    selection.canonical_model,
                    selection.canonical_artifact,
                    "original/stage",
                ],
            )
            for atom, version, source, template, text in identities():
                db.execute(
                    "INSERT INTO atom_processor.mrt_atoms VALUES (?,?,?,?,NULL,?,'active')",
                    [atom, source, template, text, version],
                )
                db.execute(
                    "INSERT INTO atom_processor.int_parsed_atoms (id,version,path,formal_sections,relations) VALUES (?,?,?,?::JSON,'{}')",
                    [
                        atom,
                        version,
                        source,
                        owner.document({"identity": text}),
                    ],
                )
            db.execute(
                "INSERT INTO atom_processor.int_parsed_atom_relations VALUES ('AN-S-5360',4,'IS_CONTAINED_BY','C214')"
            )

        def open_store():
            return owner.StructureStore(
                reader,
                reader.open_read("structure/read"),
                read,
                writer,
                writer.open_write("structure/write"),
                publish,
            )

        def change_projection(sql, parameters=()):
            handle = projector.open_write("test-race/projection-writer")
            projector.write_sql(
                handle,
                "test-race",
                "test-race",
                sql,
                parameters,
                context=drift_write,
            )

        yield root, selection, open_store, change_projection


def select(store, sql, parameters=()):
    return store.reader_adapter.read_sql(
        store.reader, "verify", sql, parameters, context=store.read
    )["data"]["rows"]


def state(store):
    return select(
        store,
        """SELECT (SELECT list(p ORDER BY basis) FROM canon.mrt_project p)::VARCHAR,
        (SELECT list(c ORDER BY id) FROM canon.mrt_components c)::VARCHAR,
        (SELECT list(e ORDER BY id) FROM canon.mrt_endpoints e)::VARCHAR,
        (SELECT list(h ORDER BY id,section) FROM canon.ops_structure_applied h)::VARCHAR,
        (SELECT list(a ORDER BY instance_id,attempt_id) FROM canon.ops_structure_attempts a)::VARCHAR""",
    )


def publish(store, publication, invocation="call"):
    return owner.publish_startup_structure(
        store, invocation, publication, attempt="issued-C214"
    )


def aborted(store, selection, invocation="call", statement_index=0):
    before = state(store)
    with pytest.raises(DatabaseCallError) as caught:
        publish(store, selection, invocation)
    details = caught.value.reply["error"]
    assert caught.value.code == "transaction_aborted"
    assert (
        caught.value.invocation_id
        == details["transaction_id"]
        == f"{invocation}/structure"
    )
    assert details["connection_id"] == store.writer.connection_id
    assert details["statement_index"] == statement_index
    assert state(store) == before
    print(
        f"Native abort: {invocation}/structure statement={statement_index} unchanged"
    )


@pytest.mark.parametrize("branch", ["canonical", "changed"])
def test_native_commit_matches_exact_attempt_and_singleton(native, branch):
    """Publish the exact attempt and refuse to overwrite it on reuse."""
    import duckdb

    root, selection, open_store, _ = native
    with duckdb.connect(str(root / "project.duckdb")) as db:
        db.execute(proposed_ddl())
        if branch == "changed":
            [(model,)] = db.execute(
                "SELECT model::VARCHAR FROM canon.mrt_model"
            ).fetchall()
            model = owner.document(
                {**json.loads(model), "fixture_change": True}
            )
            selection = replace(
                selection,
                projection_job="reproject",
                model=owner.digest(model),
                artifact="b" * 64,
            )
            db.execute(
                "UPDATE canon.mrt_model SET basis=?, model=?::JSON",
                [selection.model, model],
            )
            db.execute(
                "INSERT INTO atom_processor.ops_startup_reprojection VALUES (?,?,?,?)",
                [
                    selection.foreground_attempt,
                    selection.projection_job,
                    selection.model,
                    selection.artifact,
                ],
            )
    store = open_store()
    result = publish(store, selection)
    assert result.transaction == "call/structure"
    assert result.writer is store.writer and result.commit_id
    assert result.server_instance == selection.server_instance
    assert result.model_basis == selection.model
    attempt = select(
        store,
        """SELECT a.instance_id,a.attempt_id,a.status,a.input_basis::VARCHAR,
        p.basis,p.model_basis,p.identity_basis FROM canon.ops_structure_attempts a
        LEFT JOIN canon.mrt_project p ON p.singleton WHERE a.processor='structure'""",
    )
    [(instance, attempt_id, status, basis, structure, model, identity)] = (
        attempt
    )
    assert (instance, attempt_id, status) == (
        selection.instance_id,
        "issued-C214",
        "committed",
    )
    assert (structure, model, identity) == (
        result.structure_basis,
        result.model_basis,
        result.identity_basis,
    )
    assert json.loads(basis) == {
        "foreground_attempt": "original",
        "generation": "g2",
        "canonical_model": selection.canonical_model,
        "canonical_artifact": "a" * 64,
        "model": selection.model,
        "artifact": selection.artifact,
        "publication": "original/stage"
        if branch == "canonical"
        else "reproject/atoms",
        "identity_basis": identity,
    }
    assert select(store, "SELECT id FROM canon.mrt_components") == [["C214"]]
    assert select(store, "SELECT id FROM canon.mrt_endpoints") == [["EP26"]]
    assert select(
        store,
        "SELECT id,version,section,hash FROM canon.ops_structure_applied ORDER BY id",
    ) == [
        [atom, version, "identity", owner.digest(text)]
        for atom, version, _, _, text in sorted(identities())
    ]
    print(
        f"Native commit ({branch}): {result.transaction} commit_id={result.commit_id}"
    )
    aborted(store, selection, "duplicate-attempt", statement_index=12)


@pytest.mark.parametrize(
    "case",
    [
        "active-only",
        "wrong-generation",
        "newer-done",
        "wrong-model-content",
        "unexpected-refresh",
        "missing-refresh",
        "wrong-refresh-job",
    ],
)
def test_native_startup_guard_aborts_before_writing(native, case):
    import duckdb

    root, selection, open_store, _ = native
    if case != "active-only":
        with duckdb.connect(str(root / "project.duckdb")) as db:
            db.execute(proposed_ddl())
            if case == "newer-done":
                db.execute("""INSERT INTO anechoic_loader.stg_ops_load_attempts
                    (attempt_id,status,generation,generation_no,retained) VALUES ('newer','done','g3',3,false)""")
            elif case == "wrong-model-content":
                db.execute(
                    "UPDATE canon.mrt_model SET model=json_merge_patch(model,'{\"unmatched\":true}')"
                )
            elif case == "unexpected-refresh":
                db.execute(
                    "INSERT INTO atom_processor.ops_startup_reprojection VALUES ('original','reproject',?,?)",
                    ["b" * 64, "c" * 64],
                )
            elif case in ("missing-refresh", "wrong-refresh-job"):
                selection = replace(
                    selection,
                    projection_job="reproject",
                    canonical_model="b" * 64,
                    artifact="c" * 64,
                )
                db.execute(
                    "UPDATE anechoic_loader.stg_ops_load_attempts SET model_sha256=?",
                    [selection.canonical_model],
                )
                if case == "wrong-refresh-job":
                    db.execute(
                        "INSERT INTO atom_processor.ops_startup_reprojection VALUES ('original','other-job',?,?)",
                        [selection.model, selection.artifact],
                    )
        if case == "wrong-generation":
            selection = replace(selection, generation="g1")
    aborted(open_store(), selection, case)


@pytest.mark.parametrize("image", ["declarations", "hashes"])
def test_native_startup_rechecks_compiled_snapshot_in_batch(native, image):
    import duckdb

    root, selection, open_store, change_projection = native
    with duckdb.connect(str(root / "project.duckdb")) as db:
        db.execute(proposed_ddl())
    store = open_store()
    native_write = store.writer_adapter.write_sql

    def write_after_change(*args, **kwargs):
        if image == "declarations":
            change_projection("""UPDATE atom_processor.mrt_atoms
                SET "Content.Formal Identity"='changed' WHERE "Header.Identity.ID"='AN-S-5360' """)
        else:
            change_projection(
                "UPDATE atom_processor.int_parsed_atoms SET formal_sections='{}' WHERE id='AN-S-5360'"
            )
        return native_write(*args, **kwargs)

    with patch.object(
        store.writer_adapter, "write_sql", side_effect=write_after_change
    ) as write:
        aborted(store, selection, f"drift-{image}", statement_index=1)
    write.assert_called_once()


def test_missing_startup_identity_hash_refuses_before_writing(native):
    import duckdb

    root, selection, open_store, _ = native
    with duckdb.connect(str(root / "project.duckdb")) as db:
        db.execute(proposed_ddl())
        db.execute(
            "DELETE FROM atom_processor.int_parsed_atoms WHERE id='AN-S-5360'"
        )
    store = open_store()
    with (
        patch.object(store.writer_adapter, "write_sql") as write,
        pytest.raises(ValueError, match="retained identity hashes"),
    ):
        publish(store, selection)
    write.assert_not_called()


def test_regular_publication_does_not_require_startup_catalog_or_write_attempt(
    native,
):
    _, selection, open_store, _ = native
    store = open_store()
    result = owner.publish_structure(store, "regular", selection.model)
    assert result.transaction == "regular/structure" and result.commit_id
    assert select(
        store, "SELECT count(*) FROM canon.ops_structure_attempts"
    ) == [[0]]
    print(
        f"Native regular EP26: {result.transaction} commit_id={result.commit_id}; no startup attempt"
    )


def test_unknown_write_propagates_once(native):
    _, selection, open_store, _ = native
    store = open_store()
    unknown = DatabaseOutcomeUnknown("test transport outcome unknown")
    with (
        patch.object(
            store.writer_adapter, "write_sql", side_effect=unknown
        ) as write,
        pytest.raises(DatabaseOutcomeUnknown) as caught,
    ):
        publish(store, selection)
    assert caught.value is unknown
    write.assert_called_once()
