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
