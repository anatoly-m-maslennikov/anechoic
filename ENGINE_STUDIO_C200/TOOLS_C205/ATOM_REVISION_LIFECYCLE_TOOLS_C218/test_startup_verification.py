"""Direct owner-local verification against disposable native C202.

The test plays the missing host handoff; it does not exercise EP11 or install
any endpoint. C214 success uses the proposed C217 DDL, not Active-only DDL.
"""

import json
import os
import subprocess
import time
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest
from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.API_BACKEND_C206.IWE_CONSOLE_SERVICES_C221 import (
    _startup_verification as c221,
)
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.startup_grants import (
    _Issuer,
    _new_config,
)
from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    BatchAdmissionContext,
    C209Adapter,
    DatabaseCallError,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214 import (
    regular_structure as c214,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214.test_startup_structure import (
    MRT,
    active,
    identities,
    proposed_ddl,
    published_model,
)

from . import _startup_verification as c218

_ATTEMPT = "issued-structure"
_RECORD = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")


@dataclass(frozen=True, slots=True, config=_RECORD)
class _FixtureScope:
    project: str
    runtime: str
    instance_id: str


@dataclass(frozen=True, slots=True, config=_RECORD)
class _FixtureCredential:
    socket_path: InstanceOf[Path]
    instance_id: str
    component: str
    token: str
    operations: tuple[str, ...]


@dataclass(frozen=True, slots=True, config=_RECORD)
class _FixtureAdmission:
    project_root: InstanceOf[Path]
    control_root: InstanceOf[Path]
    project_declaration: InstanceOf[Path]
    database_path: InstanceOf[Path]
    scope: InstanceOf[_FixtureScope]
    socket_path: InstanceOf[Path]
    server_instance: str


@contextmanager
def _native_c202(binary):
    """Provision a disposable native DB with the current C209 owner grants."""
    with TemporaryDirectory(prefix="c218-startup-", dir="/tmp") as name:
        root = Path(name).resolve()
        socket = root / "db.sock"
        config_path = root / "grants.json"
        database = root / "project.duckdb"
        scope = _FixtureScope(
            project="c218-test-project",
            runtime="c218-test-runtime",
            instance_id=str(uuid4()),
        )
        config = _new_config()
        issuer = _Issuer(database, scope, config, ref_prefix="0/")
        create = issuer.context("C201", "provision_database")
        config["create_database"].append(
            {**issuer.row(create), "path": str(database)}
        )
        structure, query = issuer._tool_grants(fresh=True)
        runtime = issuer.owner("C201", "RO", (("read_sql", False),))
        fd = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(config, stream)

        credential = _FixtureCredential(
            socket_path=socket,
            instance_id=scope.instance_id,
            component="C209",
            token=issuer.bearer,
            operations=(
                "create_database",
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        )

        def adapter_for(context):
            return C209Adapter(
                socket,
                context,
                credential=credential,
                server_instance=config["server_instance"],
            )

        env = {**os.environ, "ANECHOIC_C202_RUNTIME_TOKEN": token_urlsafe(32)}
        with subprocess.Popen(
            [str(binary), "--c202", str(socket), str(config_path)],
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
                            f"C218 C202 fixture did not start: {process.poll()}"
                        )
                    time.sleep(0.03)
                adapter_for(create).provision_database("create")
                yield (
                    root,
                    scope,
                    socket,
                    adapter_for,
                    (*structure, query, runtime),
                )
            finally:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=8)


def seed(
    db,
    publication,
    canonical,
    effective,
    project_root,
    control_root,
    declaration,
    *,
    proposed,
):
    db.execute(
        "CREATE SCHEMA canon; CREATE SCHEMA anechoic_loader; CREATE SCHEMA atom_processor"
    )
    db.execute(MRT)
    for atom in (5855, 5880, 5881, 5883, 5884, 5886, 5887, 5888, 5908, 5909):
        db.execute(active(atom).split("```sql\n", 1)[1].split("\n```", 1)[0])
    if proposed:
        db.execute(proposed_ddl())
    db.execute(
        "INSERT INTO canon.mrt_model (basis,model) VALUES (?,?::JSON)",
        [publication.model, effective],
    )
    db.execute(
        """INSERT INTO anechoic_loader.stg_ops_load_attempts
        (status,retained,generation_no,attempt_id,generation,startup_id,project_id,runtime_id,instance_id,
         database_id,storage_id,server_instance,model_sha256,artifact_sha256,stage_transaction_id)
         VALUES ('done',true,1,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [
            publication.foreground_attempt,
            publication.generation,
            publication.startup_id,
            publication.project,
            publication.runtime,
            publication.instance_id,
            publication.database,
            publication.storage_id,
            publication.server_instance,
            c214.digest(canonical),
            publication.canonical_artifact,
            "foreground/stage",
        ],
    )
    if publication.projection_job is not None:
        db.execute(
            "INSERT INTO atom_processor.ops_startup_reprojection VALUES (?,?,?,?)",
            [
                publication.foreground_attempt,
                publication.projection_job,
                publication.model,
                publication.artifact,
            ],
        )
    for atom, version, source, template, text in identities():
        source = str(
            declaration
            if template == "project_declaration"
            else control_root / source
        )
        assert Path(source).is_relative_to(project_root)
        db.execute(
            "INSERT INTO atom_processor.mrt_atoms VALUES (?,?,?,?,NULL,?,'active')",
            [atom, source, template, text, version],
        )
        db.execute(
            """INSERT INTO atom_processor.int_parsed_atoms (id,version,path,formal_sections,relations)
            VALUES (?,?,?,?::JSON,'{}')""",
            [atom, version, source, c214.document({"identity": text})],
        )
    db.execute(
        "INSERT INTO atom_processor.int_parsed_atom_relations VALUES ('AN-S-5360',4,'IS_CONTAINED_BY','C214')"
    )


@dataclass(frozen=True, slots=True, config=_RECORD)
class _Observed:
    attempt_id: str
    structure_basis: str
    foreground_attempt: str
    generation: str
    canonical_model: str
    canonical_artifact: str
    model: str
    artifact: str
    publication: str
    identity_basis: str


def _select_settled(adapter, handle, read, publication) -> _Observed | None:
    """Observe settlement without a C214 reply or an owner tool call."""
    rows = adapter.read_sql(
        handle,
        "observe-structure",
        """
        SELECT a.status,a.input_basis::VARCHAR,p.basis,p.identity_basis,p.model_basis, a.attempt_id
        FROM canon.ops_structure_attempts a LEFT JOIN canon.mrt_project p ON p.singleton
        WHERE a.instance_id=? AND a.attempt_id=? AND a.processor='structure'""",
        [publication.instance_id, _ATTEMPT],
        context=read,
    )["data"]["rows"]
    if not rows:
        return None
    [(status, raw, structure, identity, model, attempt)] = rows
    assert (
        status == "committed"
        and attempt == _ATTEMPT
        and structure
        and identity
    )
    assert model == publication.model
    expected = _Observed(
        attempt_id=attempt,
        structure_basis=structure,
        foreground_attempt=publication.foreground_attempt,
        generation=publication.generation,
        canonical_model=publication.canonical_model,
        canonical_artifact=publication.canonical_artifact,
        model=publication.model,
        artifact=publication.artifact,
        publication=publication.pin,
        identity_basis=identity,
    )
    assert json.loads(raw) == {
        key: value
        for key, value in asdict(expected).items()
        if key not in {"attempt_id", "structure_basis"}
    }
    return expected


@pytest.mark.parametrize("branch", ["canonical", "changed", "active-only"])
def test_native_opens_and_checks_each_owner_only_after_exact_settlement(
    monkeypatch, branch
):
    """Require exact settlement, not merely a singleton and a native opening."""
    binary = os.environ.get("C214_C202_TEST_BINARY")
    if not binary:
        pytest.skip("set C214_C202_TEST_BINARY to a native C202 binary")
    import duckdb

    with _native_c202(Path(binary).resolve(strict=True)) as (
        root,
        scope,
        socket,
        adapter_for,
        grants,
    ):
        write, structure_read, author, query, runtime = grants
        project = root
        control = root / "_anechoic_anechoic"
        declaration = root / "project.md"
        database = root / "project.duckdb"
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
        canonical = c214.document(model)
        changed = branch == "changed"
        effective = (
            c214.document({**model, "fixture_change": True})
            if changed
            else canonical
        )
        native_runtime = adapter_for(runtime.opening)
        publication = c214.StartupPublication(
            scope.project,
            scope.runtime,
            scope.instance_id,
            runtime.opening.database,
            runtime.opening.storage_id,
            native_runtime._server_instance,
            "startup",
            "foreground",
            "g2",
            c214.digest(canonical),
            "a" * 64,
            c214.digest(effective),
            ("b" if changed else "a") * 64,
            "refresh" if changed else None,
        )
        with duckdb.connect(str(database)) as db:
            seed(
                db,
                publication,
                canonical,
                effective,
                project,
                control,
                declaration,
                proposed=branch != "active-only",
            )

        events = []
        open_native = C209Adapter._open
        read_native = C209Adapter.read_sql

        def open_owner(adapter, invocation, mode):
            result = open_native(adapter, invocation, mode)
            if result.original_component in {"C218", "C221"}:
                events.append(
                    (result.original_component, "open", result.connection_id)
                )
            return result

        def read_owner(
            adapter, handle, invocation, sql, parameters=(), *, context=None
        ):
            if handle.original_component in {"C218", "C221"}:
                events.append(
                    (handle.original_component, "read", handle.connection_id)
                )
            return read_native(
                adapter, handle, invocation, sql, parameters, context=context
            )

        monkeypatch.setattr(C209Adapter, "_open", open_owner)
        monkeypatch.setattr(C209Adapter, "read_sql", read_owner)
        observer = native_runtime.open_read("startup-observer")
        (runtime_read,) = runtime.statements
        assert (
            _select_settled(
                native_runtime, observer, runtime_read, publication
            )
            is None
        )
        assert not events
        reader = adapter_for(structure_read.opening)
        writer = adapter_for(write.opening)
        publish = write.statements[1]
        assert isinstance(publish, BatchAdmissionContext)
        store = c214.StructureStore(
            reader,
            reader.open_read("structure-read"),
            structure_read.statements[0],
            writer,
            writer.open_write("structure-write"),
            publish,
        )
        if branch == "active-only":
            with pytest.raises(DatabaseCallError, match="transaction_aborted"):
                c214.publish_startup_structure(
                    store, "structure", publication, attempt=_ATTEMPT
                )
            assert (
                _select_settled(
                    native_runtime, observer, runtime_read, publication
                )
                is None
            )
            assert not events
            return
        c214.publish_startup_structure(
            store, "structure", publication, attempt=_ATTEMPT
        )
        observed = _select_settled(
            native_runtime, observer, runtime_read, publication
        )
        assert observed is not None and not events
        events.append("settled")
        admission = _FixtureAdmission(
            project_root=project,
            control_root=control,
            project_declaration=declaration,
            database_path=database,
            scope=scope,
            socket_path=socket,
            server_instance=publication.server_instance,
        )
        target = (
            project,
            control,
            database,
            publication.project,
            publication.runtime,
            publication.instance_id,
            publication.database,
            publication.storage_id,
            publication.server_instance,
        )
        pins = asdict(observed)
        author_basis = c218._SettledStructure(*target, **pins)
        query_basis = c221._SettledStructure(*target, **pins)
        assert asdict(author_basis) == asdict(query_basis)
        author_adapter = adapter_for(author.opening)
        query_adapter = adapter_for(query.opening)
        (author_read,) = author.statements
        (query_read,) = query.statements
        with pytest.raises(ValueError, match="issued C218"):
            c218._open_verified_reader(
                admission, query_adapter, query_read, author_basis
            )
        with pytest.raises(ValueError, match="C209 execute grant denied"):
            c221._open_verified_reader(
                admission, query_adapter, author_read, query_basis
            )
        with pytest.raises(ValueError, match="issued C221"):
            c221._open_verified_reader(
                admission,
                query_adapter,
                query_read,
                replace(query_basis, control_root=root / "foreign"),
            )
        with pytest.raises(ValueError, match="issued C218"):
            c218._open_verified_reader(
                admission,
                author_adapter,
                author_read,
                replace(author_basis, instance_id="foreign-instance"),
            )
        assert events == ["settled"]

        author_handle = c218._open_verified_reader(
            admission, author_adapter, author_read, author_basis
        )
        query_handle = c221._open_verified_reader(
            admission, query_adapter, query_read, query_basis
        )
        assert events == [
            "settled",
            ("C218", "open", author_handle.connection_id),
            ("C218", "read", author_handle.connection_id),
            ("C221", "open", query_handle.connection_id),
            ("C221", "read", query_handle.connection_id),
        ]
        assert author_handle.connection_id != query_handle.connection_id
        assert author_handle.mode == query_handle.mode == "RO"
        assert author.opening.authority_ref != query.opening.authority_ref

        with pytest.raises(ValueError, match="one exact committed C214"):
            c218._open_verified_reader(
                admission,
                author_adapter,
                author_read,
                replace(author_basis, attempt_id="absent"),
            )
        with pytest.raises(ValueError, match="committed C214 startup basis"):
            c221._open_verified_reader(
                admission,
                query_adapter,
                query_read,
                replace(query_basis, artifact="foreign-artifact"),
            )
        with pytest.raises(ValueError, match="committed C214 startup basis"):
            c218._open_verified_reader(
                admission,
                author_adapter,
                author_read,
                replace(author_basis, identity_basis="foreign-identities"),
            )
