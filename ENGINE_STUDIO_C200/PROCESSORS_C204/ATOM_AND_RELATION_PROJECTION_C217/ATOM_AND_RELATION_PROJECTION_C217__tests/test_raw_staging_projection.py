"""Exercise the emitted raw-body C217 verdict SQL against DuckDB."""

import json
import os
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def sql_program():
    lean = os.environ.get("C217_TEST_LEAN")
    if not lean:
        pytest.skip(
            "Set C217_TEST_LEAN and LEAN_PATH to a compiled Stage1 projection package"
        )
    source = Path(__file__).with_name("RawStagingCheckpoint.lean")
    completed = subprocess.run(
        [lean, "--run", str(source)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_raw_staging_verdicts_preserve_heading_evidence(sql_program):
    duckdb = pytest.importorskip("duckdb")
    db = duckdb.connect(":memory:")
    db.execute(
        "CREATE TABLE staged(path VARCHAR, filename VARCHAR, header JSON, content VARCHAR)"
    )
    db.execute(
        "CREATE TABLE issued_root(path VARCHAR, id VARCHAR, parent VARCHAR)"
    )
    db.execute(
        "INSERT INTO issued_root VALUES ('/project/project.md','C00',NULL)"
    )
    db.execute(
        "CREATE TABLE admitted_roster(path VARCHAR, id VARCHAR, parent VARCHAR)"
    )
    db.execute(
        "INSERT INTO admitted_roster VALUES ('/project/declare.md','C200','C00')"
    )
    good = "Preface\r\n## Summary\r\nReady body\r\n## Decision\r\nKeep raw text\r\n## Details\r\n```lean\r\n## not a heading\r\n```\r\n"
    repeated = good + "## Decision\r\nRepeated evidence\r\n"
    header = {
        "atom_family": "SPEC",
        "atom_id": "AN-S-1",
        "tier": 2,
        "context": {"template": "decision", "viewpoint": "SWE"},
        "state": {"status": "active", "version": 1},
        "container": {"component": "C200"},
    }
    db.executemany(
        "INSERT INTO staged VALUES (?, ?, ?, ?)",
        [
            ("/project/good.md", "good.md", json.dumps(header), good),
            (
                "/project/repeated.md",
                "repeated.md",
                json.dumps(header | {"atom_id": "AN-S-2"}),
                repeated,
            ),
            (
                "/project/ticket.md",
                "ticket.md",
                json.dumps({"atom_family": "TKT"}),
                "ticket",
            ),
        ],
    )
    roster = sql_program["roster"]
    assert db.execute(roster["sql"], roster["parameters"]).fetchall() == [
        ("/project/project.md", "C00", None),
    ]
    verdicts = sql_program["verdicts"]
    result = db.execute(verdicts["sql"], verdicts["parameters"])
    columns = [column[0] for column in result.description]
    fields = [
        columns.index(field) for field in ("filename", "content", "message")
    ]
    rows = sorted(
        tuple(row[index] for index in fields) for row in result.fetchall()
    )
    assert rows[0][0] == "good.md"
    assert rows[0][2] is None
    assert json.loads(rows[0][1])["Decision"] == "Keep raw text"
    assert "## not a heading" in json.loads(rows[0][1])["Details"]
    assert rows[1] == ("repeated.md", None, "Decision: Repeated section")
    assert rows[2] == (
        "ticket.md",
        None,
        "Atom family: Ticket is outside this Project projection",
    )
    assert db.execute(
        "SELECT content FROM staged WHERE filename='repeated.md'"
    ).fetchone() == (repeated,)

    db.execute("DROP TABLE staged")
    db.execute(
        "CREATE TABLE staged(path VARCHAR, filename VARCHAR, header JSON, content JSON)"
    )
    legacy_sections = {
        "Summary": "Legacy",
        "Decision": "Keep sections",
        "Details": "Existing body",
    }
    db.execute(
        "INSERT INTO staged VALUES (?, ?, ?, ?)",
        [
            "/p/legacy.md",
            "legacy.md",
            json.dumps(header),
            json.dumps(legacy_sections),
        ],
    )
    legacy = sql_program["legacy"]
    result = db.execute(legacy["sql"], legacy["parameters"])
    columns = [column[0] for column in result.description]
    row = result.fetchone()
    assert row is not None
    assert row[columns.index("message")] is None
    assert json.loads(row[columns.index("content")]) == legacy_sections


def _install_projection(db, sql_program):
    db.execute(
        "CREATE TABLE atom_processor.int_parsed_atoms (id VARCHAR,version UBIGINT,path VARCHAR,formal_sections JSON,relations JSON)"
    )
    db.execute(
        "CREATE TABLE atom_processor.int_parsed_atom_relations (source VARCHAR,source_version UBIGINT,relation VARCHAR,target VARCHAR)"
    )
    db.execute(
        "CREATE TABLE atom_processor.ops_parse_atom_issues (path VARCHAR,id VARCHAR,version UBIGINT,code VARCHAR,message VARCHAR)"
    )
    db.execute(sql_program["mrt_ddl"])


def test_owned_publication_pins_stg_and_commits_cursor_with_mrt(sql_program):
    duckdb = pytest.importorskip("duckdb")
    db = duckdb.connect(":memory:")
    db.execute("CREATE SCHEMA anechoic_loader")
    db.execute("CREATE SCHEMA atom_processor")
    db.execute(
        "CREATE TABLE anechoic_loader.stg_atoms (filepath VARCHAR,filename VARCHAR,header JSON,content VARCHAR,valid_from UBIGINT,valid_until UBIGINT)"
    )
    db.execute(
        "CREATE TABLE anechoic_loader.stg_ops_load_attempts (attempt_id VARCHAR,generation VARCHAR,generation_no UBIGINT,status VARCHAR,retained BOOLEAN)"
    )
    _install_projection(db, sql_program)
    project = Path(__file__).resolve().parents[4]
    ddl_path = (
        project
        / "_anechoic_anechoic/ENGINE_STUDIO_C200/PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217/02_ready/AN-S-5931-SWE-TABLE_DDL--define-publication-commit-markers.md"
    )
    db.execute(ddl_path.read_text().split("```sql\n")[1].split("```")[0])
    header = {
        "atom_family": "SPEC",
        "tier": 2,
        "container": {"component": "C00"},
        "context": {"template": "decision", "viewpoint": "SWE"},
        "state": {"status": "active", "version": 1},
    }
    for number in (1, 2, 3):
        db.execute(
            "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES (?, ?, ?, 'done', TRUE)",
            [f"stage-{number}", f"g{number}", number],
        )
        db.execute(
            "INSERT INTO anechoic_loader.stg_atoms VALUES (?, ?, ?, ?, ?, ?)",
            [
                f"/project/{number}.md",
                f"{number}.md",
                json.dumps(header | {"atom_id": f"AN-S-{number}"}),
                f"## Summary\nGeneration {number}\n## Decision\nKeep it\n## Details\nTest it",
                number,
                number + 1 if number < 3 else None,
            ],
        )

    def claim(generation, predecessor):
        db.execute(
            "INSERT INTO atom_processor.ops_publication_commits VALUES ('p','db',repeat('a',64),?,?,'runtime','instance','writer',?,?,'dispatching')",
            [
                generation,
                predecessor,
                f"publish-{generation}",
                f"tx-{generation}",
            ],
        )

    def run(name):
        db.execute("BEGIN")
        try:
            for statement in sql_program[name]:
                db.execute(statement["sql"], statement["parameters"])
            result = db.fetchone()
            db.execute("COMMIT")
            return result
        except duckdb.Error:
            db.execute("ROLLBACK")
            raise

    claim(1, None)
    assert run("first") == (True, 1)
    assert db.execute(
        'SELECT "Header.Identity.ID" FROM atom_processor.mrt_atoms'
    ).fetchall() == [("AN-S-1",)]
    claim(3, 1)
    with pytest.raises(
        duckdb.Error,
        match="Invalid C217 publication claim or staged generation",
    ):
        run("skip")
    claim(2, 1)
    with pytest.raises(
        duckdb.Error,
        match="Invalid C217 publication claim or staged generation",
    ):
        run("next")
    # Resolve the conflicting claim before allowing generation 2 to publish.
    db.execute(
        "UPDATE atom_processor.ops_publication_commits SET settlement='aborted' WHERE generation_no=3"
    )
    assert run("next") == (True, 2)
    assert db.execute(
        'SELECT "Header.Identity.ID" FROM atom_processor.mrt_atoms'
    ).fetchall() == [("AN-S-2",)]
    assert db.execute(
        "SELECT id FROM atom_processor.int_parsed_atoms"
    ).fetchall() == [("AN-S-2",)]
    assert db.execute(
        "SELECT generation_no FROM atom_processor.ops_publication_commits WHERE settlement='committed' ORDER BY 1"
    ).fetchall() == [(1,), (2,)]
    assert db.execute(
        "SELECT count(*) FROM anechoic_loader.stg_atoms"
    ).fetchone() == (3,)


def _recording_writer(db, lose_reply=None):
    from unittest.mock import MagicMock

    from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
        AdmissionContext,
        BatchAdmissionContext,
        C209Adapter,
        Connection,
        DatabaseOutcomeUnknown,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
        JournalReader,
        Writer,
    )

    sent = []
    connection = Connection(
        "open",
        "db",
        "storage",
        "p",
        "runtime",
        "instance",
        "writer",
        "RW",
        "C217",
        object(),
    )
    batch = BatchAdmissionContext(
        "p",
        "runtime",
        "instance",
        "db",
        "storage",
        "fixture",
        "publish_atoms_and_relations",
        "batch-grant",
        original_component="C217",
    )
    adapter = MagicMock(spec=C209Adapter)
    adapter._server_instance = "fixture-server"

    def write(handle, invocation, transaction, *, statements, batch_context):
        assert (
            handle is connection
            and invocation == transaction
            and batch_context is batch
        )
        sent.append(transaction)
        db.execute("BEGIN")
        results = []
        try:
            for sql, parameters in statements:
                result = db.execute(sql, parameters)
                results.append(
                    {
                        "column_names": [
                            column[0] for column in result.description
                        ],
                        "rows": [list(row) for row in result.fetchall()],
                    }
                )
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        if transaction == lose_reply:
            raise DatabaseOutcomeUnknown("Lost fixture transport reply")
        return {
            "invocation_id": invocation,
            "results": results,
            "outcome": {
                "settlement": "committed",
                "transaction_id": transaction,
                "connection_id": connection.connection_id,
                "commit_id": "commit-" + transaction,
            },
        }

    reader = Connection(
        "open-read",
        "db",
        "storage",
        "p",
        "runtime",
        "instance",
        "reader",
        "RO",
        "C217",
        object(),
    )
    read_grant = AdmissionContext(
        "p",
        "runtime",
        "instance",
        "db",
        "storage",
        "fixture",
        "read_sql",
        "read-grant",
        original_component="C217",
    )

    def read(handle, invocation, sql, parameters, *, context):
        assert (
            handle is reader
            and context is read_grant
            and invocation.endswith("/check")
        )
        return {
            "data": {
                "rows": [
                    list(row) for row in db.execute(sql, parameters).fetchall()
                ]
            }
        }

    adapter.write_sql.side_effect = write
    adapter.read_sql.side_effect = read
    return Writer(
        adapter, connection, batch, JournalReader(adapter, reader, read_grant)
    ), sent


def test_transition_recaptures_disk_before_new_int_and_mrt(
    sql_program, tmp_path
):
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._raw_storage_transition import (
        Approval,
        TargetDDL,
        plan,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._checkpoint import (
        Basis,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._file_capture import (
        CheckpointInput,
        FileCapture,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._staging import (
        stage_transaction,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
        Change,
        LoadRequest,
        Scope,
        WatcherAdmission,
    )

    duckdb = pytest.importorskip("duckdb")
    db = duckdb.connect(":memory:")
    db.execute("CREATE SCHEMA anechoic_loader")
    db.execute("CREATE SCHEMA atom_processor")
    specs = (
        Path(__file__).resolve().parents[4]
        / "_anechoic_anechoic/ENGINE_STUDIO_C200"
    )

    def declaration(atom, folder):
        text = next(specs.glob(f"**/{folder}/{atom}-*.md")).read_text()
        return text.split("```sql\n")[1].split("```")[0].strip()

    db.execute(declaration("AN-S-5853", "_SWE"))
    db.execute(
        "CREATE TABLE anechoic_loader.stg_ops_load_attempts (attempt_id VARCHAR,generation VARCHAR,generation_no UBIGINT,status VARCHAR,retained BOOLEAN)"
    )
    db.execute(
        "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES ('legacy','g7',7,'done',true)"
    )
    db.execute(
        "INSERT INTO anechoic_loader.stg_atoms VALUES ('/legacy/a.md',7,NULL,'a.md','{}','{\"Summary\":\"legacy map\"}')"
    )
    _install_projection(db, sql_program)
    db.execute(
        'INSERT INTO atom_processor.mrt_atoms ("Header.Identity.ID","Header.Revision.version") VALUES (\'AN-S-99\',1)'
    )
    target = TargetDDL(
        *(
            declaration(atom, "02_ready")
            for atom in ("AN-S-5853", "AN-S-5935", "AN-S-5931")
        )
    )
    layout, name = db.execute(
        "SELECT sha256(sql),current_database() FROM duckdb_tables() WHERE schema_name='anechoic_loader' AND table_name='stg_atoms'"
    ).fetchone()
    approval = Approval(name, "g7", 7, layout, target.digest())
    db.execute("BEGIN")
    for sql, params in plan(approval, target):
        db.execute(sql, params)
    db.execute("COMMIT")
    assert db.execute(
        "SELECT count(*) FROM atom_processor.mrt_atoms"
    ).fetchone() == (0,)

    root = tmp_path / "control"
    root.mkdir()
    body = "\r\n## Summary\r\nFresh disk capture\r\n## Decision\r\nRetain raw body\r\n## Details\r\nReproject\r\n"
    header = {
        "atom_family": "SPEC",
        "atom_id": "AN-S-8",
        "tier": 2,
        "container": {"component": "C00"},
        "context": {"template": "decision", "viewpoint": "SWE"},
        "state": {"status": "active", "version": 1},
    }
    (root / "AN-S-8.md").write_bytes(
        ("---\r\n" + json.dumps(header) + "\r\n---\r\n" + body).encode()
    )
    scope = Scope("p", "runtime", "instance")
    watcher = WatcherAdmission(scope, "watch", (str(root),))
    capture = FileCapture(
        watcher,
        raw_markdown=True,
        checkpoint=CheckpointInput(
            Basis("p", str(root), "", "AN-", 1), 7, 8, None
        ),
    )
    request = LoadRequest(
        "stage-8",
        scope,
        "watch",
        "g8",
        "g7",
        "continuous",
        watcher.roots,
        tuple(Change("changed", path) for path in capture.initial_paths()),
        reconcile=True,
    )
    captured = capture(request)
    db.execute(
        "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES ('stage-8',NULL,NULL,'started',false)"
    )
    db.execute("BEGIN")
    for sql, params in stage_transaction(
        request,
        captured.changes,
        checkpoint=captured.checkpoint,
        raw_markdown=True,
    ):
        db.execute(sql, params)
    db.execute("COMMIT")
    assert db.execute(
        "SELECT content FROM anechoic_loader.stg_atoms"
    ).fetchone() == (body,)
    assert db.execute(
        "SELECT count(*) FROM atom_processor.mrt_atoms"
    ).fetchone() == (0,)

    from hashlib import sha256

    from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
        Request,
        publish_once,
    )

    artifact = json.dumps(sql_program["artifact"]).encode()
    digest = sha256(artifact).hexdigest()
    issued = Request(
        "p",
        "db",
        "runtime",
        "instance",
        "a" * 64,
        "publish-8",
        8,
        None,
        "stage-8",
        "g8",
        "/project/project.md",
    )
    writer, sent = _recording_writer(db)
    with pytest.raises(ValueError, match="Unpinned C217 publication artifact"):
        publish_once(writer, issued, artifact, "0" * 64)
    assert not sent
    from dataclasses import replace

    from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
        DatabaseOutcomeUnknown,
    )

    uncertain = replace(issued, invocation="lost-8")
    losing_writer, losing_sent = _recording_writer(
        db, lose_reply="lost-8/claim"
    )
    with pytest.raises(
        DatabaseOutcomeUnknown, match="Lost fixture transport reply"
    ):
        publish_once(losing_writer, uncertain, artifact, digest)
    assert losing_sent == ["lost-8/reserve", "lost-8/claim"]
    with pytest.raises(
        DatabaseOutcomeUnknown, match="publication intent; no replay"
    ):
        publish_once(losing_writer, uncertain, artifact, digest)
    assert losing_sent == ["lost-8/reserve", "lost-8/claim"]
    assert db.execute(
        "SELECT settlement FROM atom_processor.ops_publication_commits"
    ).fetchone() == ("dispatching",)
    # Fixture supplies independent proof that this publication was not sent.
    db.execute(
        "UPDATE atom_processor.ops_publication_commits SET settlement='aborted' WHERE invocation_id='lost-8'"
    )
    published = publish_once(writer, issued, artifact, digest)
    assert (
        published.request == issued
        and published.transaction_id == "publish-8/publication"
    )
    assert sent == [
        "publish-8/reserve",
        "publish-8/claim",
        "publish-8/publication",
    ]
    assert db.execute(
        "SELECT id FROM atom_processor.int_parsed_atoms"
    ).fetchall() == [("AN-S-8",)]
    assert db.execute(
        'SELECT "Header.Identity.ID","Content.Summary" FROM atom_processor.mrt_atoms'
    ).fetchall() == [("AN-S-8", "Fresh disk capture")]
    assert db.execute(
        "SELECT content FROM anechoic_loader.stg_atoms_legacy_sections"
    ).fetchone() == ('{"Summary":"legacy map"}',)
