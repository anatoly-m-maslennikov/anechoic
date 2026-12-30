"""Build and admit the independent publication program without a release."""

import json
import os
import shutil
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.linux_canon.prepare_container_canon__shared import (
    verify_staged_projection_artifacts,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._generated_layout import (
    admit_packaged_raw_publication,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
    Request,
    _bind,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.build_projection_layout import (
    build_projection_artifacts,
    write_projection_artifacts,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (
    RECEIPT,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.projection_artifacts.projection_layout__shared import (
    RAW_PROGRAM_FILENAME,
)


@pytest.fixture
def image(tmp_path):
    if not (image_path := os.environ.get("C217_TEST_IMAGE")):
        pytest.skip("requires checked host C213 package")
    host = Path(image_path).resolve(strict=True)
    repo = Path(__file__).resolve().parents[4]
    package = tmp_path / "model-package"
    model = tmp_path / "model.json"
    shutil.copytree(host / "model-package", package)
    shutil.copy2(host / "model.json", model)
    artifacts = build_projection_artifacts(
        repo,
        host / "lean/bin/lean",
        model,
        package,
        host / "formal-package",
        host / "rule-package",
        effective=False,
    )
    write_projection_artifacts(tmp_path, *artifacts)
    result = SimpleNamespace(model=model, package=package)
    _seal(result)
    return result


def _seal(image):
    root = image.model.parent
    files = (
        root / "projection-layout.json",
        root / RAW_PROGRAM_FILENAME,
        root / "projection-program.json",
        image.package / RECEIPT,
    )
    lines = [
        f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root)}"
        for p in files
    ]
    (root / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    return lines


def test_raw_publication_package_honors_inventory_and_layout_pair(image):
    root = image.model.parent
    raw = root / RAW_PROGRAM_FILENAME
    lines = _seal(image)
    assert verify_staged_projection_artifacts(root, lines)
    checked = admit_packaged_raw_publication(image)
    assert checked.model_digest == sha256(image.model.read_bytes()).hexdigest()
    issued = Request(
        "p",
        "db",
        "runtime",
        "instance",
        checked.artifact_digest,
        "publish",
        1,
        None,
        "stage",
        "g1",
        "/control/root.md",
    )
    bound = _bind(
        checked.payload, checked.payload_digest, issued.bindings("writer")
    )
    assert bound[0][1][:3] == ["p", "db", checked.artifact_digest]
    assert bound[-1][1][-2:] == [1, None]
    assert all("INSERT INTO anechoic_loader" not in sql for sql, _ in bound)

    tampered = json.loads(raw.read_bytes())
    tampered["layout_sha256"] = "0" * 64
    raw.write_text(json.dumps(tampered))
    with pytest.raises(ValueError, match="admitted artifact digest"):
        admit_packaged_raw_publication(image)
    with pytest.raises(
        ValueError, match="does not bind raw-publication-program.json"
    ):
        verify_staged_projection_artifacts(root, lines)
    lines = _seal(image)
    with pytest.raises(
        ValueError, match="does not match the admitted layout and Model"
    ):
        admit_packaged_raw_publication(image)
    with pytest.raises(
        ValueError, match="does not match the admitted layout and Model"
    ):
        verify_staged_projection_artifacts(root, lines)


@pytest.mark.skipif(
    not os.environ.get("C211_TEST_C202"), reason="requires native C202"
)
def test_native_raw_publication_uses_durable_cursor_across_owners(image):
    from dataclasses import replace
    from uuid import uuid4

    from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
        DatabaseCallError,
        DatabaseOutcomeUnknown,
    )
    from ENGINE_STUDIO_C200.LIBRARIES.schema_setup.declarations import (
        owner_catalog,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._generated_layout import (
        admit_raw_publication_lane,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_catchup import (
        ForegroundTarget,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
        JournalReader,
        Writer,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.ANECHOIC_LOADER_C211__tests.c211_process import (
        _ddl,
    )

    from .native_projection_fixture import (
        install_model,
        install_owner,
        native_projection_project,
    )

    specs = (
        Path(__file__).resolve().parents[4]
        / "_anechoic_anechoic/ENGINE_STUDIO_C200"
    )
    catalog = owner_catalog(specs, "C217")
    journal_ddl = (
        next(specs.glob("**/02_ready/AN-S-5931-*.md"))
        .read_text()
        .split("```sql\n", 1)[1]
        .split("```", 1)[0]
    )
    definition = json.loads(
        (image.model.parent / "projection-layout.json").read_bytes()
    )["layout"]
    with native_projection_project(
        Path(os.environ["C211_TEST_C202"]), None
    ) as (root, _, _, grants, adapter):
        install_model(adapter, grants, image.model)
        projector, first_writer = install_owner(
            adapter, grants.projection_rw, grants.projection_setup
        )
        projector.write_sql(
            first_writer,
            "raw-layout",
            "raw-layout",
            batch_context=grants.projection_setup,
            statements=[
                (journal_ddl, []),
                (definition["definition"], []),
                (definition["view"], []),
            ],
        )
        staging = adapter(grants.writer)
        stage_writer = staging.open_write("fixture-stage")
        staging.write_sql(
            stage_writer,
            "raw-layout-stg",
            "raw-layout-stg",
            batch_context=grants.loader_setup,
            statements=[
                ("CREATE SCHEMA anechoic_loader", []),
                (_ddl("AN-S-5855"), []),
                (_ddl("AN-S-5853", ready=True), []),
            ],
        )
        store = adapter(grants.projection_ro)
        reader = store.open_read("cursor-reader")
        journal = JournalReader(store, reader, grants.projection_read)
        project_root = str(root / "project")
        declaration = project_root + "/declaration.md"

        def admit(handle):
            return admit_raw_publication_lane(
                image,
                catalog,
                Writer(projector, handle, grants.projection_batch, journal),
                invocation=uuid4().hex,
                project_root=project_root,
                declaration=declaration,
                declaration_sha256="a" * 64,
            )

        def observe(sql):
            return journal.read(uuid4().hex, sql)["data"]["rows"]

        def stage(number):
            header = {
                "atom_family": "SPEC",
                "atom_id": f"AN-S-{number}",
                "tier": 2,
                "container": {"component": "C00"},
                "context": {"template": "decision", "viewpoint": "SWE"},
                "state": {"status": "active", "version": 1},
            }
            name = f"AN-S-{number}.md"
            body = f"## Summary\nGeneration {number}\n## Decision\nKeep it\n## Details\nTest it"
            tx = f"fixture-stage-{number}"
            staging.write_sql(
                stage_writer,
                tx,
                tx,
                batch_context=grants.batch,
                statements=[
                    (
                        "INSERT INTO anechoic_loader.stg_ops_load_attempts (attempt_id,generation,generation_no,status,retained) VALUES (?,?,?,'done',true)",
                        [f"a{number}", f"g{number}", number],
                    ),
                    (
                        "UPDATE anechoic_loader.stg_atoms SET valid_until=? WHERE valid_until IS NULL",
                        [number],
                    ),
                    (
                        "INSERT INTO anechoic_loader.stg_atoms (filepath,filename,header,content,valid_from) VALUES (?,?,?::JSON,?,?)",
                        [
                            project_root + "/" + name,
                            name,
                            json.dumps(header),
                            body,
                            number,
                        ],
                    ),
                ],
            )

        lane = admit(first_writer)
        assert lane.advance() is None
        stage(1)
        stage(2)
        first = lane.through(ForegroundTarget("a1", "g1"))
        assert lane.marker_confirmed(first)
        assert observe(
            'SELECT "Content.Summary" FROM atom_processor.mrt_atoms'
        ) == [["Generation 1"]]
        stage(3)
        stage(4)
        later = admit(projector.open_write("publication-after-restart"))
        assert later.basis == lane.basis
        assert not later.marker_confirmed(
            replace(first, transaction_id="uncorrelated")
        )
        with pytest.raises(
            ValueError, match="cannot be confirmed by this owner"
        ):
            later.through(ForegroundTarget("a1", "g1"))
        with pytest.raises(ValueError, match="not retained"):
            later.through(ForegroundTarget("a2", "g4"))
        copied = replace(later, declaration_sha256="b" * 64)
        with pytest.raises(ValueError, match="durable cursor"):
            copied.advance()
        for retained in (False, True):
            tx = uuid4().hex
            staging.write_sql(
                stage_writer,
                tx,
                tx,
                batch_context=grants.batch,
                statements=[
                    (
                        "UPDATE anechoic_loader.stg_ops_load_attempts SET retained=? WHERE generation_no=2",
                        [retained],
                    ),
                ],
            )
            if not retained:
                with pytest.raises(ValueError, match="cannot skip"):
                    later.through(ForegroundTarget("a3", "g3"))
        third = later.through(ForegroundTarget("a3", "g3"))
        assert third.request.predecessor == 2 and later.marker_confirmed(third)
        assert observe(
            "SELECT generation_no,predecessor_no FROM atom_processor.ops_publication_commits ORDER BY generation_no"
        ) == [[1, None], [2, 1], [3, 2]]
        assert observe(
            'SELECT "Content.Summary" FROM atom_processor.mrt_atoms'
        ) == [["Generation 3"]]
        broken = replace(
            later,
            guards=(*later.guards, ("SELECT error('test abort');", [])),
        )
        with pytest.raises(DatabaseCallError) as error:
            broken.advance()
        assert error.value.code == "transaction_aborted"
        assert observe(
            "SELECT settlement FROM atom_processor.ops_publication_commits WHERE generation_no=4"
        ) == [["aborted"]]
        fourth = later.advance()
        assert (
            fourth is not None
            and fourth.request.target == 4
            and later.marker_confirmed(fourth)
        )
        assert later.advance() is None
        assert observe(
            'SELECT "Content.Summary" FROM atom_processor.mrt_atoms'
        ) == [["Generation 4"]]
        assert observe("SELECT count(*) FROM anechoic_loader.stg_atoms") == [
            [4]
        ]
        projector.write_sql(
            first_writer,
            "fixture-unknown",
            "fixture-unknown",
            batch_context=grants.projection_batch,
            statements=[
                (
                    "INSERT INTO atom_processor.ops_publication_commits VALUES (?,?,?,?,?,?,?,?,?,?,'dispatching')",
                    [
                        first_writer.project,
                        first_writer.database,
                        later.basis,
                        5,
                        4,
                        first_writer.runtime,
                        first_writer.instance_id,
                        first_writer.connection_id,
                        "lost",
                        "lost/publication",
                    ],
                ),
            ],
        )
        with pytest.raises(DatabaseOutcomeUnknown, match="Unresolved C217"):
            later.advance()


@pytest.fixture
def raw_startup(image):
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.packaged_admission import (
        InstalledStartup,
    )
    from ENGINE_STUDIO_C200.LIBRARIES.schema_setup.declarations import (
        owner_catalog,
        raw_publication_catalog,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._compiler import (
        ImageBasis,
    )

    if not (binary := os.environ.get("C211_TEST_C202")):
        pytest.skip("requires native C202")
    specs = _studio_specs()
    host = Path(os.environ["C217_TEST_IMAGE"])
    return InstalledStartup(
        Path(binary),
        ImageBasis(
            image.model,
            image.package,
            host / "lean/bin/lean",
            host / "formal-package",
            host / "rule-package",
        ),
        raw_publication_catalog(specs, "C211", ready=True),
        raw_publication_catalog(specs, "C217", ready=True),
        owner_catalog(specs, "C213"),
    )


def _studio_specs():
    return (
        Path(__file__).resolve().parents[4]
        / "_anechoic_anechoic/ENGINE_STUDIO_C200"
    )


def test_packaged_raw_project_cold_then_retained_start(raw_startup, capfd):
    from dataclasses import replace
    from tempfile import TemporaryDirectory
    from time import monotonic, sleep
    from uuid import uuid4

    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._atomic_resident import (
        RawResidentProject,
        atomic_resident_projects,
    )
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.packaged_admission import (
        PackagedProject,
        _ResidentRetainedProject,
    )
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.project_discovery import (
        ProjectSelection,
    )
    from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210._checkpoint_evidence import (
        local_version_evidence,
    )
    from ENGINE_STUDIO_C200.LIBRARIES.schema_setup.declarations import (
        owner_catalog,
    )

    specs = _studio_specs()
    startup = raw_startup
    with TemporaryDirectory(prefix="raw-project-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        project = root / "project"
        control = project / "_anechoic"
        control.mkdir(parents=True)
        declaration = (
            project / "AN-S-1-SWE-PROJECT_DECLARATION--declare-fixture.md"
        )
        declaration.write_text("admitted fixture declaration")
        selected = ProjectSelection(
            project,
            control,
            declaration,
            "fixture",
            "AN-",
            sha256(declaration.read_bytes()).hexdigest(),
        )
        header = {
            "atom_family": "SPEC",
            "atom_id": "AN-S-2",
            "tier": 2,
            "container": {"component": "C00"},
            "context": {"template": "decision", "viewpoint": "SWE"},
            "state": {"status": "active", "version": 1},
        }
        carrier = control / "AN-S-2.md"

        def put(summary):
            carrier.write_bytes(
                (
                    "---\r\n"
                    + json.dumps(header)
                    + "\r\n---\r\n## Summary\r\n"
                    + summary
                    + "\r\n## Decision\r\nKeep it\r\n## Details\r\nVerify it\r\n"
                ).encode()
            )

        def summary(journal):
            return journal.read(
                uuid4().hex,
                'SELECT "Content.Summary" FROM atom_processor.mrt_atoms',
            )["data"]["rows"]

        put("Cold")
        old_basis = None
        warm_can_reuse = False
        for name in ("cold", "warm"):
            state = root / name
            state.mkdir(mode=0o700)
            owners, database = startup.prepare_projects(
                (selected,), state, resident_staging=True
            )
            with (
                database,
                atomic_resident_projects(owners, state / "c211.sock") as (
                    resident,
                ),
            ):
                assert isinstance(resident, RawResidentProject)
                assert resident.readiness is None
                with pytest.raises(
                    ValueError, match="no Ready raw publication"
                ):
                    _ = resident.committed_model_image
                capfd.readouterr()
                resident.start()
                captured = capfd.readouterr()
                logs = [
                    json.loads(line)
                    for line in captured.err.splitlines()
                    if line.startswith(
                        '{"component": "C211", "event": "batch_committed"'
                    )
                ]
                (foreground,) = [
                    event
                    for event in logs
                    if event["attempt"] == resident.staging.attempt
                ]
                assert foreground["body_reads"] == (
                    0 if name == "warm" and warm_can_reuse else 1
                )
                assert foreground["reused_bodies"] == (
                    1 if name == "warm" and warm_can_reuse else 0
                )
                receipt = resident.readiness
                assert receipt is not None
                assert receipt.request.target >= (1 if name == "cold" else 3)
                assert (
                    receipt.request.stage_attempt == resident.staging.attempt
                )
                assert (
                    resident.staging.started is not None
                    and resident.staging.started.stage is not None
                )
                expected = "Cold" if name == "cold" else "Continuous"
                journal = resident._raw.lane.writer.journal
                assert summary(journal) == [[expected]]
                if name == "cold":
                    old_basis = receipt.request.publication_basis
                    put("Continuous")
                    deadline = monotonic() + 7
                    while monotonic() < deadline and summary(journal) != [
                        ["Continuous"]
                    ]:
                        resident.advance_publication()
                        sleep(0.05)
                    assert summary(journal) == [["Continuous"]]
                    ((version,),) = journal.read(
                        uuid4().hex,
                        "SELECT file_version FROM anechoic_loader.stg_watch_checkpoint WHERE entry_kind='file'",
                    )["data"]["rows"]
                    warm_can_reuse = json.loads(version)[2]
                    if (
                        os.uname().sysname == "Darwin"
                        and local_version_evidence(
                            control, control.stat().st_dev
                        )
                        is not None
                    ):
                        assert warm_can_reuse
                else:
                    assert (
                        receipt.request.publication_basis == old_basis
                        and receipt.request.predecessor is not None
                    )

        legacy = replace(
            startup,
            loader=owner_catalog(specs, "C211"),
            projector=owner_catalog(specs, "C217"),
        )
        legacy_root = root / "legacy-project"
        legacy_control = legacy_root / "_anechoic"
        legacy_control.mkdir(parents=True)
        legacy_declaration = legacy_root / declaration.name
        shutil.copy2(declaration, legacy_declaration)
        legacy_selection = replace(
            selected,
            root=legacy_root,
            control=legacy_control,
            declaration=legacy_declaration,
        )
        legacy_state = root / "legacy-state"
        legacy_state.mkdir(mode=0o700)
        (legacy_owner,), legacy_db = legacy.prepare_projects(
            (legacy_selection,), legacy_state, resident_staging=True
        )
        assert isinstance(legacy_owner, PackagedProject)
        with legacy_db:
            legacy_owner.prepare_atomic_loader()
        refuse_state = root / "refuse-state"
        refuse_state.mkdir(mode=0o700)
        owners, retained_db = startup.prepare_projects(
            (legacy_selection,), refuse_state, resident_staging=True
        )
        address = refuse_state / "c211.sock"
        with retained_db:
            with (
                pytest.raises(
                    ValueError, match="Retained C211 schema differs"
                ),
                atomic_resident_projects(owners, address),
            ):
                pytest.fail("Legacy retained schema started a raw loader")
            assert not address.exists()
            owner = owners[0]
            assert isinstance(owner, _ResidentRetainedProject)
            grant = owner._checkpoint_grants
            assert grant is not None
            reader = owner._adapter(grant.opening)
            handle = reader.open_read("inspect-preserved-legacy")
            (read,) = grant.statements
            observed = reader.read_sql(
                handle,
                "inspect",
                "SELECT typeof(first(content)) FROM anechoic_loader.stg_atoms",
                context=read,
            )
            assert observed["data"]["rows"] == [["JSON"]]

        _verify_explicit_migration_and_reopen(
            startup,
            legacy_owner.admission.database_path,
            legacy_selection,
            root,
            header,
        )


def _verify_explicit_migration_and_reopen(
    startup, database, selection, root, header
):
    from uuid import uuid4

    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._atomic_resident import (
        RawResidentProject,
        atomic_resident_projects,
    )
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._raw_storage_transition import (
        Approval,
        TargetDDL,
        plan,
    )

    duckdb = pytest.importorskip("duckdb")
    legacy_map = '{"Summary":"old map, not a source body"}'
    filename = "AN-S-2.md"
    carrier = selection.control / filename
    body = "## Summary\r\nFresh post-transition body\r\n## Decision\r\nKeep raw text\r\n## Details\r\nRetain old interval\r\n"
    carrier.write_bytes(
        ("---\r\n" + json.dumps(header) + "\r\n---\r\n" + body).encode()
    )
    definitions = {
        row.name: row.sql
        for row in (
            *startup.loader.declarations,
            *startup.projector.declarations,
        )
    }
    ddl = TargetDDL(
        *(
            definitions[name]
            for name in (
                "anechoic_loader.stg_atoms",
                "anechoic_loader.stg_watch_checkpoint",
                "atom_processor.ops_publication_commits",
            )
        )
    )
    # Only the disposable fixture owns this quiesced database. No automatic migration.
    with duckdb.connect(str(database)) as db:
        db.execute(
            "INSERT INTO anechoic_loader.stg_ops_load_attempts (attempt_id,generation,generation_no,status,retained) VALUES ('legacy-attempt','legacy-gen',1,'done',true)"
        )
        db.execute(
            "INSERT INTO anechoic_loader.stg_atoms (filepath,filename,header,content,valid_from) VALUES (?,?,?::JSON,?::JSON,1)",
            [str(carrier), filename, json.dumps(header), legacy_map],
        )
        db.execute(
            'INSERT INTO atom_processor.mrt_atoms ("Header.Identity.ID", "Header.Revision.version") VALUES (\'AN-S-99\',1)'
        )
        name, digest = db.execute(
            "SELECT current_database(), sha256(sql) FROM duckdb_tables() WHERE schema_name='anechoic_loader' AND table_name='stg_atoms'"
        ).fetchone()
        approval = Approval(name, "legacy-gen", 1, digest, ddl.digest())
        db.execute("BEGIN")
        for sql, parameters in plan(approval, ddl):
            db.execute(sql, parameters)
        db.execute("COMMIT")
        assert db.execute(
            "SELECT count(*) FROM atom_processor.mrt_atoms"
        ).fetchone() == (0,)

    state = root / "after-transition"
    state.mkdir(mode=0o700)
    owners, server = startup.prepare_projects(
        (selection,), state, resident_staging=True
    )
    with (
        server,
        atomic_resident_projects(owners, state / "c211.sock") as (resident,),
    ):
        assert isinstance(resident, RawResidentProject)
        assert resident.readiness is None
        resident.start()
        receipt = resident.readiness
        assert receipt is not None and receipt.request.target == 2
        assert receipt.request.predecessor is None
        journal = resident._raw.lane.writer.journal

        def query(sql):
            return journal.read(uuid4().hex, sql)["data"]["rows"]

        assert query(
            "SELECT content,valid_from,valid_until FROM anechoic_loader.stg_atoms_legacy_sections"
        ) == [[legacy_map, 1, None]]
        assert query(
            "SELECT content,valid_from,valid_until FROM anechoic_loader.stg_atoms"
        ) == [[body, 2, None]]
        assert query("SELECT id FROM atom_processor.int_parsed_atoms") == [
            ["AN-S-2"]
        ]
        assert query(
            'SELECT "Content.Summary" FROM atom_processor.mrt_atoms'
        ) == [["Fresh post-transition body"]]
