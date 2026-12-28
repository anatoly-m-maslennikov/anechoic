"""Exercise the C217 draft against disposable DuckDB, not a launch or grant."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from ENGINE_STUDIO_C200.LIBRARIES.carrier_read__shared import carrier_json_parts
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._catalog import (
    CATALOG,
)

ROOT = Path.cwd()
ATOMS = ROOT / "_anechoic_anechoic/ENGINE_STUDIO_C200"
C217 = "PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217"
PROJECT = "/fixture/AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"
ATTEMPTS = "anechoic_loader.stg_ops_load_attempts"
RECEIPT = "atom_processor.ops_startup_reprojection"
TABLES = (ATTEMPTS, "anechoic_loader.stg_atoms") + tuple(
    "atom_processor." + name
    for name in (
        "int_parsed_atoms",
        "int_parsed_atom_relations",
        "ops_parse_atom_issues",
        "mrt_atoms",
        "ops_startup_reprojection",
    )
)


def ddl(number):
    (carrier,) = ATOMS.glob(f"**/_SWE/AN-S-{number}-SWE-TABLE_DDL*.md")
    return carrier.read_text().split("```sql\n")[1].split("\n```")[0]


def stage(db, path, raw, end=None):
    header, content = carrier_json_parts(raw, Path(path))
    db.execute(
        "INSERT INTO anechoic_loader.stg_atoms VALUES (?,1,?,?,?::JSON,?::JSON)",
        [path, end, Path(path).name, json.dumps(header), json.dumps(content)],
    )


def state(db):
    return db.execute(CATALOG).fetchall(), [
        db.table(name).order("ALL").fetchall() for name in TABLES
    ]


def run_case(db, plan, *, refusal=None, before_commit=None):
    before = state(db)
    db.execute("BEGIN")
    result = []
    try:
        for step in plan:
            result = db.execute(step["sql"], step["parameters"]).fetchall()
    except duckdb.Error as error:
        db.execute("ROLLBACK")
        assert refusal and refusal in str(error), str(error)
        assert state(db) == before
        return None
    if before_commit:
        before_commit(before)
    db.execute("COMMIT")
    assert refusal is None, "Expected transaction refusal"
    return result


def decode(data):
    try:
        return json.loads(data)
    except ValueError as error:
        raise AssertionError("Malformed JSON in startup refresh fixture") from error


def main(lean, canonical, effective):
    raw, model = [(p / "model.json").read_bytes() for p in (canonical, effective)]
    basis, changed = [sha256(data).hexdigest() for data in (raw, model)]
    artifact, changed_artifact = [
        sha256((p / "projection-program.json").read_bytes()).hexdigest()
        for p in (canonical, effective)
    ]
    layout, target = [
        decode((p / "projection-layout.json").read_bytes())["layout"]
        for p in (canonical, effective)
    ]
    delta = decode((effective / "projection-program.json").read_bytes())["statements"]
    assert basis != changed and layout != target
    draft = Path(__file__).parent
    with TemporaryDirectory(prefix="c217-refresh-", dir=ROOT / ".anechoic_tmp") as tmp:
        temp = Path(tmp)
        driver = temp / "Review.lean"
        driver.write_text(
            "import effective_project_model\nimport DraftC217StartupRefreshCompletion\n"
            + (
                ROOT / "ENGINE_STUDIO_C200" / C217 / "BuildNativeProjection.lean"
            ).read_text()
            + "\n"
            + (draft / "StartupRefreshReview.lean.inc").read_text()
        )
        request = temp / "request.json"

        def lower(args, mode="lower"):
            request.write_text(json.dumps(args))
            try:
                result = subprocess.check_output(
                    [
                        lean,
                        "-DwarningAsError=true",
                        "--root=" + tmp,
                        "--run",
                        driver,
                        mode,
                        request,
                    ],
                    stderr=subprocess.STDOUT,
                )
            except subprocess.CalledProcessError as error:
                raise AssertionError(error.output.decode()) from error
            return decode(result) if mode == "lower" else {}

        with duckdb.connect(str(temp / "project.duckdb")) as db:
            for create in (
                "CREATE SCHEMA anechoic_loader",
                "CREATE SCHEMA atom_processor",
                "CREATE SCHEMA canon",
            ):
                db.execute(create)
            for number in (5853, 5880, 5881, 5882, 5884, 5885):
                db.execute(ddl(number))
            db.execute(ddl(5855))
            for key in ("definition", "view"):
                db.execute(layout[key])
            (old,) = db.execute(CATALOG).fetchall()
            with duckdb.connect(":memory:") as expected:
                expected.execute("CREATE SCHEMA atom_processor")
                expected.execute(ddl(5880))
                for key in ("definition", "view"):
                    expected.execute(target[key])
                (new,) = expected.execute(CATALOG).fetchall()
            db.execute(
                "INSERT INTO canon.mrt_model VALUES (?,?::JSON)",
                [changed, model.decode()],
            )
            db.executemany(
                "INSERT INTO canon.mrt_resolved_templates(id,basis,template) VALUES (?,?,?::JSON)",
                [(t["id"], changed, json.dumps(t)) for t in decode(model)["templates"]],
            )
            ((templates,),) = db.execute(
                "SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR))::VARCHAR "
                "FROM canon.mrt_resolved_templates t"
            ).fetchall()
            db.execute(
                "INSERT INTO anechoic_loader.stg_ops_load_attempts "
                "(attempt_id,status,generation_no,retained,generation,startup_id,"
                "project_id,runtime_id,instance_id,database_id,storage_id,server_instance,model_sha256,"
                "artifact_sha256,stage_transaction_id) VALUES ('foreground','done',2,true,'foreground-gen',"
                "'startup','project','runtime','instance','database','storage','server',?,?,'foreground/stage')",
                [basis, artifact],
            )
            for src in (
                ROOT / Path(PROJECT).name,
                ATOMS.parent
                / "01_TIER_1_ARCHITECTURE/AN-S-5307-SWE-COMPONENT_DECLARATION--declare-studio.md",
                ATOMS
                / "_SWE/AN-S-5309-SWE-COMPONENT_DECLARATION--declare-db-server.md",
            ):
                stage(db, "/fixture/" + src.name, src.read_bytes())
            header = """---
atom_family: SPEC
atom_id: AN-S-9002
container: {component: C202}
tier: 0
context: {template: project_axiom, viewpoint: SWE}
state: {status: active, version: 1}
---

## Summary
New axiom

## Project Axiom Text
Retained before foreground generation.
"""
            stage(
                db, "/fixture/AN-S-9002-SWE-PROJECT_AXIOM--fixture.md", header.encode()
            )
            stage(
                db, "/fixture/closed.md", header.replace("9002", "9003").encode(), end=2
            )
            stage(
                db,
                "/fixture/ticket.md",
                b"---\natom_family: TKT\n---\n\n## Summary\nOutside projection\n",
            )
            db.execute(
                'INSERT INTO atom_processor.mrt_atoms ("Header.Identity.ID","Header.Revision.version") '
                "VALUES ('stale',1)"
            )
            emitted = lower(
                args := [
                    *old,
                    *new,
                    target["view"],
                    templates,
                    PROJECT,
                    basis,
                    artifact,
                    changed,
                    changed_artifact,
                    "issued-job",
                ]
            )
            assert emitted["delta"] == {"layout": target, "statements": delta}, (
                "Effective ordinary artifact drifted"
            )
            for index, bad in ((9, basis), (10, artifact), (10, "bad"), (11, " ")):
                refused = [*args]
                refused[index] = bad
                lower(refused, "refuse")
            schema = emitted["ddl"]
            db.execute(schema["sql"], schema["parameters"])
            plan = emitted["refresh"]
            assert len(plan) == 18 and plan[-1]["sql"].startswith(
                f"INSERT INTO {RECEIPT}"
            )
            assert all(
                len(duckdb.extract_statements(step["sql"])) == 1 for step in plan
            )
            assert not any(
                x["sql"].startswith(
                    (f"UPDATE {ATTEMPTS}", "INSERT INTO anechoic_loader")
                )
                for x in plan
            )
            print(
                "PASS checked ordinary output unchanged; malformed and unchanged startup refused"
            )
            # Mutable database evidence is checked even when the paired package pins are unchanged.
            ((template_id, payload),) = db.execute(
                "SELECT id,template FROM canon.mrt_resolved_templates LIMIT 1"
            ).fetchall()
            db.execute(
                "UPDATE canon.mrt_resolved_templates SET template='{}'::JSON WHERE id=?",
                [template_id],
            )
            run_case(db, plan, refusal="startup reprojection basis")
            db.execute(
                "UPDATE canon.mrt_resolved_templates SET template=?::JSON WHERE id=?",
                [payload, template_id],
            )
            db.execute(
                "INSERT INTO anechoic_loader.stg_ops_load_attempts(attempt_id,status) VALUES ('ordinary','started')"
            )
            run_case(db, plan, refusal="startup reprojection basis")
            db.execute(
                "UPDATE anechoic_loader.stg_ops_load_attempts SET status='done',generation_no=3,"
                "generation='newer',retained=true WHERE attempt_id='ordinary'"
            )
            run_case(db, plan, refusal="startup reprojection basis")
            db.execute(
                "DELETE FROM anechoic_loader.stg_ops_load_attempts WHERE attempt_id='ordinary'"
            )
            db.execute(
                "UPDATE anechoic_loader.stg_ops_load_attempts SET startup_id='foreign' WHERE attempt_id='foreground'"
            )
            run_case(db, plan, refusal="startup reprojection basis")
            db.execute(
                "UPDATE anechoic_loader.stg_ops_load_attempts SET startup_id='startup' WHERE attempt_id='foreground'"
            )
            db.execute("DROP VIEW atom_processor.mrt_current_hashes")
            db.execute(
                "CREATE VIEW atom_processor.mrt_current_hashes AS SELECT 0 AS foreign_definition"
            )
            run_case(db, plan, refusal="startup table or hash view")
            db.execute("DROP VIEW atom_processor.mrt_current_hashes")
            db.execute(layout["view"])
            print(
                "PASS exact Templates, startup marker, newer or in-flight staging, and paired layout guarded"
            )
            corrupt = [
                *plan[:-1],
                {**plan[-1], "parameters": [*plan[-1]["parameters"][:-1], "bad"]},
            ]
            run_case(db, corrupt, refusal="CHECK constraint failed")
            read_job = (
                "SELECT projection_job,foreground_attempt_id,model_sha256,artifact_sha256 "
                "FROM atom_processor.ops_startup_reprojection WHERE projection_job=?"
            )
            expected = [("issued-job", "foreground", changed, changed_artifact)]

            def visible_only_after_commit(before):
                with db.cursor() as peer:
                    assert state(peer) == before
                    assert peer.execute(read_job, ["issued-job"]).fetchall() == []

            staged_before = state(db)[1][:2]
            assert (
                run_case(db, plan, before_commit=visible_only_after_commit) == expected
            )
            assert db.execute(read_job, ["issued-job"]).fetchall() == expected
            assert db.execute(read_job, ["unissued"]).fetchall() == []
            assert state(db)[0] == [new] and state(db)[1][:2] == staged_before
            assert db.execute(
                'SELECT "Content.Project Axiom Text" FROM atom_processor.mrt_atoms '
                "WHERE \"Header.Identity.ID\"='AN-S-9002'"
            ).fetchall() == [("Retained before foreground generation.",)]
            assert (
                db.execute(
                    "SELECT path FROM atom_processor.int_parsed_atoms WHERE path LIKE '%closed%' "
                    "OR path LIKE '%ticket%'"
                ).fetchall()
                == []
            )
            assert (
                db.execute(
                    "SELECT path FROM atom_processor.ops_parse_atom_issues WHERE path LIKE '%ticket%'"
                ).fetchall()
                == []
            )
            print(
                "PASS late receipt refusal rolled back all writes; successful receipt and replacement visible only at commit"
            )

            # Physical-reuse control (identical reflected definitions supplied on both sides).
            db.execute("DELETE FROM atom_processor.ops_startup_reprojection")
            same = lower([*new, *args[2:]])["refresh"]
            assert len(same) == 14 and not any(
                x["sql"].startswith("DROP VIEW") for x in same
            )
            db.execute(
                "DELETE FROM atom_processor.mrt_atoms WHERE \"Header.Identity.ID\"='AN-S-9002'"
            )
            assert run_case(db, same) == expected
            other_job = [
                *same[:-1],
                {
                    **same[-1],
                    "parameters": [
                        "foreground",
                        "other-job",
                        changed,
                        changed_artifact,
                    ],
                },
            ]
            run_case(db, other_job, refusal="Duplicate key")
            assert state(db)[0] == [new] and state(db)[1][:2] == staged_before
            assert db.execute(
                "SELECT count(*) FROM atom_processor.mrt_atoms WHERE \"Header.Identity.ID\"='AN-S-9002'"
            ).fetchone() == (1,)
            print(
                "PASS identical definitions reuse the catalog but rebuild live data; duplicate foreground refused"
            )


if __name__ == "__main__":
    _, lean, canonical, effective = sys.argv
    main(
        Path(lean).resolve(strict=True),
        Path(canonical).resolve(strict=True),
        Path(effective).resolve(strict=True),
    )
