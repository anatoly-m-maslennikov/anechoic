"""Offline transition tests for AN-T-4541; no running Studio is needed."""

from dataclasses import replace
from pathlib import Path

import pytest

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._raw_storage_transition import (
    Approval,
    TargetDDL,
    plan,
)


def _ddl(specs, folder, atom):
    text = next(specs.glob(f"**/{folder}/{atom}-*.md")).read_text()
    return text.split("```sql\n", 1)[1].split("```", 1)[0].strip()


@pytest.fixture
def retained():
    duckdb = pytest.importorskip("duckdb")
    specs = (
        Path(__file__).resolve().parents[3]
        / "_anechoic_anechoic/ENGINE_STUDIO_C200"
    )
    target = TargetDDL(
        *(
            _ddl(specs, "02_ready", atom)
            for atom in ("AN-S-5853", "AN-S-5935", "AN-S-5931")
        )
    )
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE SCHEMA anechoic_loader")
        db.execute("CREATE SCHEMA atom_processor")
        db.execute(_ddl(specs, "_SWE", "AN-S-5853"))
        db.execute(_ddl(specs, "_SWE", "AN-S-5931"))
        db.execute(
            "CREATE TABLE anechoic_loader.stg_ops_load_attempts (status VARCHAR, retained BOOLEAN, generation VARCHAR, generation_no UBIGINT)"
        )
        db.execute(
            "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES ('done', true, 'g7', 7)"
        )
        db.execute(
            "INSERT INTO anechoic_loader.stg_atoms VALUES "
            "('/p/a.md', 5, 7, 'a.md', '{}', '{\"Summary\":\"old\"}'), "
            "('/p/a.md', 7, NULL, 'a.md', '{}', '{\"Summary\":\"current map\"}')"
        )
        db.execute(
            "INSERT INTO atom_processor.ops_startup_reprojection VALUES ('legacy-attempt', 'old-job', repeat('a',64), repeat('b',64))"
        )
        for statement in (
            "CREATE TABLE atom_processor.int_parsed_atom_relations AS SELECT 'old' AS id",
            "CREATE TABLE atom_processor.int_parsed_atoms AS SELECT 'old' AS id",
            "CREATE TABLE atom_processor.ops_parse_atom_issues AS SELECT 'old' AS id",
            "CREATE TABLE atom_processor.mrt_atoms AS SELECT 'old' AS id",
        ):
            db.execute(statement)
        layout, database = db.execute(
            "SELECT sha256(sql),current_database() FROM duckdb_tables() "
            "WHERE schema_name='anechoic_loader' AND table_name='stg_atoms'"
        ).fetchone()
        yield (
            db,
            Approval(database, "g7", 7, layout, target.digest()),
            target,
            duckdb.Error,
        )


def _run(db, approval, ddl):
    statements = plan(approval, ddl)
    db.execute("BEGIN")
    try:
        for sql, args in statements:
            db.execute(sql, args)
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise


def test_retained_transition_preserves_native_section_maps_as_history(
    retained,
):
    db, approval, ddl, sql_error = retained
    original = db.execute(
        "SELECT * FROM anechoic_loader.stg_atoms ORDER BY valid_from"
    ).fetchall()
    _run(db, approval, ddl)
    assert (
        db.execute(
            "SELECT * FROM anechoic_loader.stg_atoms_legacy_sections ORDER BY valid_from"
        ).fetchall()
        == original
    )
    assert db.execute(
        "SELECT typeof(first(content)),count(*) FROM anechoic_loader.stg_atoms"
    ).fetchone() == ("VARCHAR", 0)
    assert db.execute(
        "SELECT count(*) FROM anechoic_loader.stg_watch_checkpoint"
    ).fetchone() == (0,)
    assert db.execute(
        "SELECT count(*) FROM atom_processor.ops_publication_commits"
    ).fetchone() == (0,)
    assert db.execute(
        "SELECT count(*) FROM atom_processor.mrt_atoms"
    ).fetchone() == (0,)
    assert db.execute(
        "SELECT projection_job FROM atom_processor.ops_startup_reprojection"
    ).fetchall() == [("old-job",)]
    assert db.execute(
        "SELECT generation_no FROM anechoic_loader.stg_ops_load_attempts"
    ).fetchall() == [(7,)]
    with pytest.raises(sql_error, match="Unapproved legacy STG layout"):
        _run(db, approval, ddl)


def test_retained_transition_refuses_foreign_layout_or_generation(retained):
    db, approval, ddl, sql_error = retained
    with pytest.raises(sql_error, match="Wrong database, retained generation"):
        _run(db, replace(approval, retained_generation="older"), ddl)
    with pytest.raises(sql_error, match="Unapproved legacy STG layout"):
        _run(db, replace(approval, legacy_layout_sha256="a" * 64), ddl)
    with pytest.raises(ValueError, match="Unapproved raw STG declarations"):
        _run(db, approval, replace(ddl, checkpoint=ddl.checkpoint + " "))
    db.execute(
        "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES ('started', false, NULL, NULL)"
    )
    with pytest.raises(sql_error, match="unsettled STG attempt"):
        _run(db, approval, ddl)
    assert db.execute(
        "SELECT count(*) FROM anechoic_loader.stg_atoms"
    ).fetchone() == (2,)
    assert db.execute(
        "SELECT count(*) FROM atom_processor.mrt_atoms"
    ).fetchone() == (1,)


def test_retained_transition_aborts_all_writes_after_ddl_failure(retained):
    db, approval, ddl, sql_error = retained
    # Removing the derived target forces a late failure after the table rename.
    db.execute("DROP TABLE atom_processor.mrt_atoms")
    with pytest.raises(sql_error, match="mrt_atoms"):
        _run(db, approval, ddl)
    assert db.execute(
        "SELECT typeof(first(content)),count(*) FROM anechoic_loader.stg_atoms"
    ).fetchone() == ("JSON", 2)
    assert db.execute(
        "SELECT count(*) FROM atom_processor.int_parsed_atoms"
    ).fetchone() == (1,)
    assert db.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name='stg_atoms_legacy_sections'"
    ).fetchone() == (0,)
