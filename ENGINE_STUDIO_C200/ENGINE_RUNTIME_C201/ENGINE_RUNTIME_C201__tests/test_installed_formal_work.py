"""Exercise installed EP15 without launching a scheduler or supplying a publication receipt."""

import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import duckdb
import pytest

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    C209Adapter,
    Connection,
    DatabaseCallError,
)
from .._atomic_resident import AtomicResidentProject, ForegroundStartupError
from .._c202_process import SharedC202
from .._live_admission import _AdapterCredential
from .._project_database_intake import admit_project_database
from .._startup_marker import ProjectReadBinding
from ..formal_work import (
    PENDING_SQL,
    FormalTrigger,
    FormalWorkReader,
    ProjectFormalTrigger,
)
from ..startup_grants import _Issuer, _new_config

_SCOPE = ProjectReadBinding(
    "selected", "studio", "instance", "project", "storage", "server"
)
_ATOMS = (
    Path(__file__).resolve().parents[3]
    / "_anechoic_anechoic"
    / "ENGINE_STUDIO_C200"
)
_NATIVE = os.getenv("C201_TEST_C202_BINARY")


def _resident(reader, admitted, socket):
    _, _, read = reader
    owner = Mock(
        admission=Mock(
            scope=admitted,
            socket_path=socket,
            server_instance=admitted.server_instance,
            writer=replace(
                read,
                database=admitted.database,
                storage_id=admitted.storage_id,
                target="project-db",
                operation="open_write",
                original_component="C211",
            ),
        )
    )
    staging = Mock()
    return AtomicResidentProject(
        owner, staging, {}, startup_id="startup", startup_reader=reader
    )


@pytest.fixture
def port():
    socket = Path("/admitted/c202.sock")
    adapter = Mock(
        spec=C209Adapter, _server_instance=_SCOPE.server_instance, _path=socket
    )
    scope = {
        "project": _SCOPE.project,
        "runtime": _SCOPE.runtime,
        "instance_id": _SCOPE.instance_id,
        "database": _SCOPE.database,
        "storage_id": _SCOPE.storage_id,
        "original_component": "C201",
    }
    return (
        adapter,
        Connection(
            **scope,
            invocation_id="open",
            connection_id="reader",
            mode="RO",
            _owner=adapter,
        ),
        AdmissionContext(
            **scope,
            target="project-db",
            operation="read_sql",
            authority_ref="read",
        ),
    )


def _reply(*rows, columns=("valid", "builder_ranks")):
    return {"data": {"column_names": list(columns), "rows": list(rows)}}


def _triggers(*builders):
    return tuple(
        ProjectFormalTrigger(_SCOPE.project, builder) for builder in builders
    )


def test_single_snapshot_yields_project_bound_triggers_without_startup_or_build(
    port,
):
    adapter, handle, read = port
    resident = _resident(port, _SCOPE, adapter._path)
    adapter.read_sql.return_value = _reply([True, [0, 1, 2]])
    assert resident.observe_formal_work("caller-assessment") == _triggers(
        *FormalTrigger
    )
    adapter.read_sql.assert_called_once_with(
        handle, "caller-assessment", PENDING_SQL, [], context=read
    )
    adapter.open_read.assert_not_called()
    resident.staging.start.assert_not_called()
    resident._owner.bind_atomic_tools.assert_not_called()
    assert resident.readiness is None


def test_legacy_publication_diagnostic_retains_rank_only_contract(port):
    adapter, handle, grant = port
    diagnostic = FormalWorkReader(adapter, handle, grant)
    publication = Mock(
        read_context=grant, writer=handle, writer_adapter=adapter
    )
    adapter.read_sql.return_value = {"data": {"rows": [[True, [0, 2]]]}}
    assert diagnostic.pending(publication, "diagnostic") == (
        FormalTrigger.MODEL,
        FormalTrigger.FORMAL_SPEC,
    )
    adapter.read_sql.assert_called_once_with(
        handle, "diagnostic", PENDING_SQL, context=grant
    )


@pytest.mark.parametrize(
    "reply",
    [
        _reply([True, [0]], columns=("builder_ranks", "valid")),
        _reply(),
        _reply([True, []], [True, []]),
        _reply([True, [], 0]),
        _reply([False, []]),
        _reply([1, [0]]),
        _reply([True, [True]]),
        _reply([True, ["0"]]),
        _reply([True, [-1]]),
        _reply([True, [3]]),
        _reply([True, [0, 0]]),
        _reply([True, [2, 1]]),
        _reply([True, None]),
    ],
)
def test_invalid_snapshot_refuses_without_retry(port, reply):
    adapter = port[0]
    adapter.read_sql.return_value = reply
    resident = _resident(port, _SCOPE, adapter._path)
    with pytest.raises(ValueError):
        resident.observe_formal_work("bad-snapshot")
    assert adapter.read_sql.call_count == 1


@pytest.mark.parametrize(
    "field",
    [
        "project",
        "runtime",
        "instance_id",
        "database",
        "storage_id",
        "server_instance",
    ],
)
def test_foreign_admitted_binding_refuses_before_sql(port, field):
    adapter = port[0]
    resident = _resident(
        port, replace(_SCOPE, **{field: "other"}), adapter._path
    )
    with pytest.raises(ValueError, match="admitted C201 database"):
        resident.observe_formal_work("foreign-binding")
    adapter.read_sql.assert_not_called()


def test_wrong_port_or_shutdown_refuses_without_sql(port):
    adapter = port[0]
    resident = _resident(port, _SCOPE, Path("/foreign/c202.sock"))
    with pytest.raises(ValueError, match="admitted Project port"):
        resident.observe_formal_work("foreign-port")
    resident.stop()
    with pytest.raises(ForegroundStartupError, match="startup_stopped"):
        resident.observe_formal_work("stopped")
    adapter.read_sql.assert_not_called()


def _ddl(atom):
    (carrier,) = _ATOMS.glob(f"**/_SWE/AN-S-{atom}-SWE-*_DDL--*.md")
    return (
        carrier.read_text(encoding="utf-8")
        .split("```sql\n", 1)[1]
        .split("```", 1)[0]
    )


def _seed_catalog(db, case):
    db.execute("CREATE SCHEMA canon; CREATE SCHEMA atom_processor")
    db.execute("""CREATE TABLE atom_processor.mrt_atoms(
        "Header.Identity.ID" VARCHAR, "Header.Revision.version" UBIGINT,
        "Header.Revision.status" VARCHAR)""")
    for atom in ("5880", "5883", "5905", "5908"):
        db.execute(_ddl(atom))
    if case != "missing-c215":
        db.execute(_ddl("5911"))


def _seed_live(db, atom, version, sections):
    db.execute(
        "INSERT INTO atom_processor.mrt_atoms VALUES (?,?,'active')",
        [atom, version],
    )
    db.execute(
        "INSERT INTO atom_processor.int_parsed_atoms(id,version,path,formal_sections,relations) VALUES (?,?,?,?::JSON,'{}'::JSON)",
        [atom, version, f"/{atom}-{version}.md", json.dumps(sections)],
    )


def _seed_hashes(db, case):
    _seed_catalog(db, case)
    _seed_live(db, "A", 2, {"formal_claim": "same"})
    db.execute(
        "INSERT INTO canon.ops_model_applied(id,version,section,hash) VALUES ('A',1,'formal_claim',sha256('same'))"
    )
    if case == "changed":
        _seed_live(
            db,
            "B",
            1,
            {"formal_claim": "new", "contract": "new", "solution": "new"},
        )
        _seed_live(db, "C", 1, {"formal_claim": "new"})
        db.execute(
            "INSERT INTO canon.ops_structure_applied(id,version,section,hash) VALUES ('removed',1,'identity',sha256('old'))"
        )
        db.execute(
            "INSERT INTO canon.ops_formal_spec_applied(id,version,section,hash) VALUES ('B',1,'contract',sha256('old'))"
        )
    if case == "wrong-builder":
        db.execute(
            "INSERT INTO canon.ops_model_applied(id,version,section,hash) VALUES ('foreign',1,'access',sha256('old'))"
        )
    if case == "duplicate-live":
        _seed_live(db, "A", 1, {"formal_claim": "same"})


def _assert_snapshot(resident, case):
    if case == "missing-c215":
        with pytest.raises(DatabaseCallError) as failed:
            resident.observe_formal_work("native-ep15")
        assert failed.value.invocation_id == "native-ep15"
        assert failed.value.code == "invalid_input"
    elif case in {"wrong-builder", "duplicate-live"}:
        with pytest.raises(ValueError, match="Invalid formal hash snapshot"):
            resident.observe_formal_work("native-ep15")
    else:
        expected = _triggers(*FormalTrigger) if case == "changed" else ()
        assert resident.observe_formal_work("native-ep15") == expected


@pytest.mark.skipif(
    not _NATIVE, reason="Set C201_TEST_C202_BINARY to pinned C202"
)
@pytest.mark.parametrize(
    "case",
    [
        "unchanged",
        "changed",
        "wrong-builder",
        "duplicate-live",
        "missing-c215",
    ],
)
def test_native_ep15_with_active_owner_tables_and_view(case):
    assert _NATIVE is not None
    with TemporaryDirectory(prefix="ep15-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        project = root / "project"
        runtime = project / ".anechoic_runtime"
        runtime.mkdir(parents=True)
        with duckdb.connect(str(runtime / "project.duckdb")) as db:
            _seed_hashes(db, case)
            if case == "missing-c215":
                with pytest.raises(
                    duckdb.CatalogException, match="ops_formal_spec_applied"
                ):
                    db.execute(PENDING_SQL)
        config = _new_config()
        issuer = _Issuer.for_existing(
            admit_project_database(project), _SCOPE, config
        )
        issued = issuer.owner("C201", "RO", (("read_sql", False),))
        selected = replace(
            _SCOPE,
            storage_id=issued.opening.storage_id,
            server_instance=config["server_instance"],
        )
        path = root / "grants.json"
        path.touch(mode=0o600)
        path.write_text(json.dumps(config), encoding="utf-8")
        socket = root / "c202.sock"
        credential = _AdapterCredential(
            socket,
            selected.instance_id,
            "C209",
            issuer.bearer,
            ("open_database", "execute_query"),
        )
        adapter = C209Adapter(
            socket,
            issued.opening,
            credential=credential,
            server_instance=selected.server_instance,
        )
        with SharedC202(
            Path(_NATIVE).resolve(strict=True),
            socket,
            path,
            selected.server_instance,
        ).running():
            reader = (
                adapter,
                adapter.open_read("startup-ro"),
                issued.statements[0],
            )
            resident = _resident(reader, selected, socket)
            _assert_snapshot(resident, case)
            assert resident.readiness is None
