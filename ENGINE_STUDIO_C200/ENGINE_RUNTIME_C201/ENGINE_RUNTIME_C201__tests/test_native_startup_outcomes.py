"""Run the exact C201 reads through C209 and pinned C202 on a disposable DB."""

import json
import os
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pytest

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    C209Adapter,
    DatabaseCallError,
)
from .._c202_process import SharedC202
from .._live_admission import _AdapterCredential
from .._project_database_intake import admit_project_database
from .._startup_marker import ForegroundSelection
from .._startup_outcomes import (
    CheckEmptyConfig,
    IssuedModelAttempt,
    StartupReadError,
    StartupReadPins,
    read_startup_outcomes,
)
from ..startup_grants import _Issuer, _new_config

_NATIVE = os.getenv("C201_TEST_C202_BINARY")
pytestmark = pytest.mark.skipif(
    not _NATIVE, reason="Set C201_TEST_C202_BINARY to pinned C202"
)
_ATOMS = (
    Path(__file__).resolve().parents[3]
    / "_anechoic_anechoic"
    / "ENGINE_STUDIO_C200"
)
_OWNER_TABLES = ("5855", "5882", "5884", "5885", "5906", "5886", "5909")
_LAYOUT = (
    'CREATE TABLE atom_processor.mrt_atoms("Header.Carrier.File.path" VARCHAR, "Header.Revision.Ref ID" VARCHAR, '
    '"Header.Directive.Template" VARCHAR, "Header.Directive.Project Config.Viewpoint" VARCHAR, '
    '"Content.Summary" VARCHAR, "Content.Meaning" VARCHAR, "Content.Formal Declaration" VARCHAR, "Header.Revision.status" VARCHAR);'
)
_REVIEW_REPROJECTION = """CREATE TABLE atom_processor.ops_startup_reprojection (
    foreground_attempt_id VARCHAR PRIMARY KEY,
    projection_job VARCHAR NOT NULL UNIQUE CHECK (length(trim(projection_job))>0),
    model_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(model_sha256,'[0-9a-f]{64}')),
    artifact_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(artifact_sha256,'[0-9a-f]{64}'))
)"""
_CANONICAL = '{"templates":["canonical"]}'
_EFFECTIVE = '{"templates":["canonical","project"]}'
_MODEL = sha256(_CANONICAL.encode()).hexdigest()
_NEW_MODEL = sha256(_EFFECTIVE.encode()).hexdigest()
_ARTIFACT = "a" * 64
_NEW_ARTIFACT = "b" * 64
_SOURCE = ForegroundSelection(
    "project",
    "runtime",
    "instance",
    "project",
    "unissued",
    "unissued",
    "startup",
    "foreground",
    "stg-generation",
    _MODEL,
    _ARTIFACT,
)


def _schema(db):
    db.execute(
        "CREATE SCHEMA canon; CREATE SCHEMA anechoic_loader; CREATE SCHEMA atom_processor"
    )
    for atom in _OWNER_TABLES:
        (carrier,) = _ATOMS.glob(f"**/_SWE/AN-S-{atom}-SWE-TABLE_DDL--*.md")
        ddl = carrier.read_text().split("```sql\n", 1)[1].split("```", 1)[0]
        db.execute(ddl)
    db.execute(_LAYOUT)


def _seed_marker(db, source):
    db.execute(
        "INSERT INTO anechoic_loader.stg_ops_load_attempts "
        "(status,attempt_id,generation,startup_id,project_id,runtime_id,instance_id,database_id,storage_id,"
        "server_instance,model_sha256,artifact_sha256,stage_transaction_id,generation_no,retained) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,true)",
        source.committed_row(),
    )


def _seed_structure(db, source, basis, model, artifact, publication):
    pins = basis | {
        "model": model,
        "artifact": artifact,
        "publication": publication,
        "identity_basis": "identity",
    }
    db.execute(
        "INSERT INTO canon.ops_structure_attempts (instance_id,attempt_id,processor,input_basis,status) "
        "VALUES (?,'structure','structure',?::JSON,'committed')",
        [source.instance_id, json.dumps(pins)],
    )
    db.execute(
        "INSERT INTO canon.mrt_project (basis,model_basis,identity_basis,identity) VALUES ('structure-basis',?,'identity','{}'::JSON)",
        [model],
    )


def _seed(db, source, case):
    """Mirror the persisted owner columns; install the draft C217 relation only in its fixture."""
    _seed_marker(db, source)
    basis = {
        "foreground_attempt": source.attempt_id,
        "generation": source.generation,
        "canonical_model": _MODEL,
        "canonical_artifact": _ARTIFACT,
    }
    if case in {"changed", "missing-reprojection-relation"}:
        db.execute(
            "INSERT INTO canon.mrt_model VALUES (?,?::JSON)",
            [_NEW_MODEL, _EFFECTIVE],
        )
        db.execute(
            "INSERT INTO canon.ops_model_attempts (instance_id,attempt_id,processor,input_basis,status,result_model_sha256,result_artifact_sha256) "
            "VALUES (?,'build','model',?::JSON,'committed',?,?)",
            [source.instance_id, json.dumps(basis), _NEW_MODEL, _NEW_ARTIFACT],
        )
        if case == "changed":
            db.execute(_REVIEW_REPROJECTION)
            db.execute(
                "INSERT INTO atom_processor.ops_startup_reprojection VALUES (?,'refresh',?,?)",
                [source.attempt_id, _NEW_MODEL, _NEW_ARTIFACT],
            )
        _seed_structure(
            db, source, basis, _NEW_MODEL, _NEW_ARTIFACT, "refresh/atoms"
        )
        return StartupReadPins(
            IssuedModelAttempt("build", _NEW_ARTIFACT), "refresh", "structure"
        )
    db.execute(
        "INSERT INTO canon.mrt_model VALUES (?,?::JSON)", [_MODEL, _CANONICAL]
    )
    db.execute(
        "INSERT INTO canon.mrt_resolved_templates VALUES ('canonical',?,'{}'::JSON)",
        [_MODEL],
    )
    if case == "applicable":
        db.execute(
            "INSERT INTO atom_processor.mrt_atoms VALUES ('path','AN-PC-1@1','model_declaration','CONT','summary','meaning','Lean','active')"
        )
    _seed_structure(db, source, basis, _MODEL, _ARTIFACT, "foreground/stage")
    return StartupReadPins(
        CheckEmptyConfig(_LAYOUT), structure_attempt="structure"
    )


@pytest.mark.parametrize(
    "case", ["empty", "applicable", "changed", "missing-reprojection-relation"]
)
def test_native_c201_startup_outcomes(case):
    assert _NATIVE is not None
    binary = Path(_NATIVE).resolve(strict=True)
    with TemporaryDirectory(prefix="outcomes-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        project = root / "project"
        state = project / ".anechoic_runtime"
        state.mkdir(parents=True)
        target = state / "project.duckdb"
        with duckdb.connect(str(target)) as db:
            _schema(db)
        config = _new_config()
        issuer = _Issuer.for_existing(
            admit_project_database(project), _SOURCE, config
        )
        issued = issuer.owner("C201", "RO", (("read_sql", False),))
        source = replace(
            _SOURCE,
            server_instance=config["server_instance"],
            storage_id=issued.opening.storage_id,
        )
        with duckdb.connect(str(target)) as db:
            pins = _seed(db, source, case)
        path = root / "grants.json"
        path.touch(mode=0o600)
        path.write_text(json.dumps(config), encoding="utf-8")
        socket = root / "db.sock"
        credentials = _AdapterCredential(
            socket,
            source.instance_id,
            "C209",
            issuer.bearer,
            ("open_database", "execute_query"),
        )
        adapter = C209Adapter(
            socket,
            issued.opening,
            credential=credentials,
            server_instance=source.server_instance,
        )
        with SharedC202(
            binary, socket, path, source.server_instance
        ).running():
            handle = adapter.open_read("startup-open")
            reader = (adapter, handle, issued.statements[0])
            _assert_observation(reader, source, pins, case)


def _assert_observation(reader, source, pins, case):
    if case == "applicable":
        with pytest.raises(StartupReadError, match="Cannot skip"):
            read_startup_outcomes(reader, "tick", source, pins)
        return
    if case == "missing-reprojection-relation":
        with pytest.raises(DatabaseCallError) as refused:
            read_startup_outcomes(reader, "tick", source, pins)
        assert refused.value.invocation_id == "tick/reprojection"
        return
    result = read_startup_outcomes(reader, "tick", source, pins)
    assert result is not None and result.structure is not None
    assert result.structure.structure_basis == "structure-basis"
    assert result.projection.canonical == source
    assert result.projection.effective.generation == source.generation
    assert result.projection.effective.model_sha256 == (
        _NEW_MODEL if case == "changed" else _MODEL
    )
    assert result.projection.publication == (
        "refresh/atoms" if case == "changed" else "foreground/stage"
    )
