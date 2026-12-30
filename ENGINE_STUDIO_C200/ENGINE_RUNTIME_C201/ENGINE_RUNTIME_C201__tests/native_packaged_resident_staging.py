"""Verify fresh and reopened packaged C201 Ready through native C202/C211/C217."""

import argparse
import json
from dataclasses import replace
from functools import partial
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from shutil import copy2
from signal import SIGTERM
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import C209Adapter
from .. import _loader_replies, _resident_staging, packaged_admission
from .._resident_staging import start_resident_staging
from ..project_discovery import discover_enabled_projects
from ..runtime_start__shared import installed
from ..service_children import start_services
from .local_mcp_tool_gate import ROOT_CARRIER, STUDIO_CARRIER
from .orbstack_mcp_smoke import _check_ready_session, check_project_query


def reader_for(owner, prefix):
    projection = owner._projection
    adapter = owner._adapter(projection.read_open)
    reader = adapter.open_read(f"{prefix}/open")

    def rows(name, sql):
        return adapter.read_sql(
            reader, f"{prefix}/{name}", sql, context=projection.read
        )["data"]["rows"]

    return rows


def retained_objects(rows):
    return rows(
        "objects",
        """
        SELECT schema_name, table_name, table_oid, sql FROM duckdb_tables()
        WHERE database_name = current_database()
        UNION ALL
        SELECT schema_name, view_name, view_oid, sql FROM duckdb_views()
        WHERE database_name = current_database()
        ORDER BY 1, 2
    """,
    )


def check_readback(
    owner, project, publication, *, predecessor=None, version=11
):
    rows = reader_for(owner, "verify")
    root_path = str(project / ROOT_CARRIER.name)
    studio_path = str(project / "_anechoic_anechoic" / STUDIO_CARRIER.name)
    history = rows(
        "history",
        "SELECT filepath, valid_from, valid_until, json_extract(header, '$.state.version')::INT "
        "FROM anechoic_loader.stg_atoms ORDER BY filepath, valid_from",
    )
    expected = [[root_path, 1, None, 26], [studio_path, 1, None, 11]]
    if version != 11:
        expected[1][2] = 2
        expected.append([studio_path, 2, None, version])
    assert history == sorted(expected), history
    retained = rows(
        "retained",
        "SELECT attempt_id, generation, status, retained, generation_no "
        "FROM anechoic_loader.stg_ops_load_attempts ORDER BY generation_no",
    )
    publications = (
        (predecessor, publication) if predecessor else (publication,)
    )
    assert retained == [
        [
            prior.selection.attempt_id,
            prior.selection.generation,
            "done",
            True,
            serial,
        ]
        for serial, prior in enumerate(publications, 1)
    ], retained
    atoms = rows(
        "atoms",
        'SELECT "Header.Identity.ID", "Header.Carrier.File.Path" '
        "FROM atom_processor.mrt_atoms ORDER BY 1",
    )
    assert atoms == [["AN-S-3037", root_path], ["AN-S-3039", studio_path]], (
        atoms
    )
    links = rows(
        "relations",
        "SELECT source, source_version, relation, target "
        "FROM atom_processor.int_parsed_atom_relations ORDER BY 1",
    )
    assert links == [
        ["AN-S-3037", 26, "IS_CONTAINED_BY", "C00"],
        ["AN-S-3039", version, "IS_CONTAINED_BY", "C00"],
    ], links
    hashes = rows(
        "hashes",
        "SELECT DISTINCT id, version FROM atom_processor.mrt_current_hashes "
        "WHERE id = 'AN-S-3039'",
    )
    assert hashes == [["AN-S-3039", version]], hashes
    assert rows("model", "SELECT basis FROM canon.mrt_model") == [
        [publication.job.model_basis]
    ]


def check_tool_binding(project, owner, resident, publication):
    tools = owner._bind_fresh_tools(resident)
    assert tools is not None and tools.query is not None
    basis = tools.lifecycle.basis
    assert basis.owner is resident and tools.query.owner is resident
    assert basis.verify()[0] == publication
    held = basis.capture_revision(
        lambda path: (path, path.read_bytes()), "AN-S-3039", 11, "active"
    )
    assert held.publication == publication and held.versions == (11,)
    status, payload = tools.query.invoke(
        "resident-query",
        {
            "sql": 'SELECT "Header.Carrier.File.Path" FROM atom_processor.mrt_atoms ORDER BY 1'
        },
    )
    assert status == 200 and payload["exchange_id"] == "resident-query"
    assert payload["result"]["rows"] == sorted(
        [
            [str(project / ROOT_CARRIER.name)],
            [str(project / "_anechoic_anechoic" / STUDIO_CARRIER.name)],
        ]
    )
    return tools


def check_resident_services(state, residents, ports, publications):
    bindings = tuple((owner, token_urlsafe(32)) for owner in residents)
    tools = {
        owner.admission.scope.instance_id: port
        for owner, port in zip(residents, ports, strict=True)
    }
    project_folders = {
        str(owner.admission.project_root): str(owner.admission.project_root)
        for owner in residents
    }
    with start_services(
        residents[0],
        project_bindings=bindings,
        project_folders=project_folders,
        tools=tools,
    ) as children:
        backend, mcp = children
        assert set(mcp.project_folders) == set(project_folders.values())
        for owner, publication in zip(residents, publications, strict=True):
            assert owner.readiness == publication
            project = project_folders[str(owner.admission.project_root)]
            _check_ready_session(
                project,
                f"http://127.0.0.1:{mcp.port}",
                require_tools=True,
                check_local_effects=partial(
                    check_project_query, basis=publication.job.model_basis
                ),
            )
        assert backend.process.poll() is None and mcp.process.poll() is None
    assert all(child.process.returncode in (0, -SIGTERM) for child in children)


def settle(
    project, owner, resident, *, predecessor=None, layout=None, version=11
):
    instance = owner.admission.scope.instance_id
    attempt, generation = f"start-{instance}", f"generation-{instance}"
    assert owner.readiness is None and getattr(owner, "staging", None) is None
    assert resident.readiness is None
    publish = _resident_staging.publish_atoms_and_relations_from_evidence

    def check_not_yet_ready(*args, **kwargs):
        """Confirm EP38 alone does not make the resident Ready."""
        assert resident.staging.started.stage is not None
        assert resident.readiness is None
        assert kwargs["retained_layout"] is layout
        return publish(*args, **kwargs)

    with patch.object(
        _resident_staging,
        "publish_atoms_and_relations_from_evidence",
        side_effect=check_not_yet_ready,
    ) as calls:
        started = resident.start()
        calls.assert_called_once()
    staged = started.staging_reply
    assert staged.registration is not None and staged.stage is not None, (
        staged.error
    )
    reply = started.projection_reply
    assert reply is not None and reply.result is not None, reply
    publication = reply.result
    assert resident.readiness == publication
    with TestCase().assertRaisesRegex(RuntimeError, "single-use"):
        resident.start()
    assert resident.readiness == publication
    assert getattr(owner, "staging", None) is None and owner.readiness is None
    assert (
        publication.selection.attempt_id == attempt
        and publication.selection.generation == generation
    )
    assert (
        publication.selection.instance_id == owner.admission.scope.instance_id
    )
    assert publication.job.job_id == f"foreground-{attempt}"
    assert (
        publication.job.manifest
        == sha256(ROOT_CARRIER.read_bytes()).hexdigest()
    )
    assert publication.generation == f"foreground-{attempt}/atoms"
    assert vars(publication.staging_commit) == staged.stage["database_commit"]
    assert (
        publication.staging_commit.connection_id == resident.staging.writer_id
    )
    assert (
        publication.database_commit.connection_id != resident.staging.writer_id
    )
    assert (
        publication.database_commit.transaction_id
        == f"foreground-{attempt}/projection"
    )
    assert publication.database_commit.commit_id
    if predecessor is not None:
        assert publication.layout == layout == predecessor.layout
        assert publication.job.model_basis == predecessor.job.model_basis
        assert (
            publication.selection.attempt_id
            != predecessor.selection.attempt_id
        )
        assert (
            publication.selection.generation
            != predecessor.selection.generation
        )
        assert (
            publication.selection.instance_id
            != predecessor.selection.instance_id
        )
        assert (
            publication.staging_commit.commit_id
            != predecessor.staging_commit.commit_id
        )
        assert (
            publication.database_commit.commit_id
            != predecessor.database_commit.commit_id
        )
    check_readback(
        owner, project, publication, predecessor=predecessor, version=version
    )
    return publication


def check_uncorrelated_publication(startup, root):
    project = root / "uncorrelated"
    control = project / "_anechoic_anechoic"
    control.mkdir(parents=True)
    copy2(ROOT_CARRIER, project)
    copy2(STUDIO_CARRIER, control)
    settings = root / "fault.toml"
    settings.write_text(
        f"enabled_projects = {json.dumps([str(project)])}\n", encoding="utf-8"
    )
    state = root / "fault-state"
    state.mkdir(mode=0o700)
    owners, running = startup.prepare_projects(
        discover_enabled_projects(settings), state
    )
    publish = _resident_staging.publish_atoms_and_relations_from_evidence

    def wrong_generation(*args, **kwargs):
        reply = publish(*args, **kwargs)
        assert reply.result is not None, reply
        check_readback(owners[0], project, reply.result)
        return replace(
            reply, result=replace(reply.result, generation="foreign/atoms")
        )

    stop_loaders = _loader_replies.stop_loaders

    def lose_removal_reply(*args):
        confirmed_by_loader = stop_loaders(*args)
        assert confirmed_by_loader.removal is not None, confirmed_by_loader
        return _loader_replies.LoaderStop(
            None, {"code": "stop_outcome_unknown"}
        )

    with (
        running,
        patch.object(
            _loader_replies, "stop_loaders", side_effect=lose_removal_reply
        ) as stops,
        start_resident_staging(owners, state / "c211.sock") as (resident,),
    ):
        with patch.object(
            _resident_staging,
            "publish_atoms_and_relations_from_evidence",
            side_effect=wrong_generation,
        ) as calls:
            result = resident.start()
            with TestCase().assertRaisesRegex(RuntimeError, "single-use"):
                resident.start()
            calls.assert_called_once()
        reply = result.projection_reply
        assert (
            reply is not None
            and reply.is_unknown
            and reply.error == "uncorrelated_projection"
        ), reply
        assert (
            resident.readiness is None
            and resident.uncertain
            and resident.reserved_projection is not None
        )
        stop = resident.stop()
        assert stop is not None and stop.error == {
            "code": "stop_outcome_unknown"
        }
        assert stop.removal is None and resident.readiness is None
        assert not resident._stopped and not owners[0]._stopped
        assert (
            resident.staging.started
            and resident.staging.started.registration is not None
        )
        assert resident.stop() is stop
        stops.assert_called_once()
    assert not resident._stopped and not owners[0]._stopped
    assert resident.stop() is stop and stops.call_count == 1


def check_reopen(startup, projects, selected, state, predecessors):
    targets = [
        project / ".anechoic_runtime/project.duckdb" for project in projects
    ]
    pins = [
        (info.st_dev, info.st_ino)
        for info in (path.stat() for path in targets)
    ]
    studio = projects[0] / "_anechoic_anechoic" / STUDIO_CARRIER.name
    source = studio.read_text(encoding="utf-8")
    assert source.count("version: 11") == 1
    studio.write_text(
        source.replace("version: 11", "version: 12"), encoding="utf-8"
    )
    state.mkdir(mode=0o700)
    owners, running = startup.prepare_projects(
        selected, state, resident_staging=True
    )
    config = json.loads((state / "c202-grants.json").read_bytes())
    assert not config["create_database"]
    assert {row["operation"] for row in config["execute_query"]} == {
        "read_sql",
        "load_anechoic",
        "publish_atoms_and_relations",
        "compileStructure",
    }
    layouts = []
    verify = packaged_admission.verify_retained_projection_layout
    write = C209Adapter.write_sql

    def remember_layout(*args, **kwargs):
        layout = verify(*args, **kwargs)
        layouts.append(layout)
        return layout

    def reconcile_only(self, handle, invocation, transaction, **kwargs):
        """Allow lowering to use temporary DDL, never DDL on the retained DB."""
        assert (
            kwargs["batch_context"].operation == "publish_atoms_and_relations"
        )
        statements = kwargs["statements"]
        assert statements[0][1] in [
            [layout.table_sql, layout.view_sql] for layout in layouts
        ]
        ddl = [
            sql
            for sql, _ in statements
            if sql.startswith(("CREATE ", "DROP ", "ALTER "))
        ]
        unexpected = [
            sql[:140]
            for sql in ddl
            if not sql.startswith(
                (
                    "CREATE TEMP TABLE ",
                    "CREATE TEMP VIEW ",
                    "DROP TABLE temp.main.",
                    "DROP VIEW temp.main.",
                )
            )
        ]
        assert not unexpected, unexpected
        return write(self, handle, invocation, transaction, **kwargs)

    address = state / "c211.sock"
    with (
        running as server,
        patch.object(
            packaged_admission,
            "verify_retained_projection_layout",
            side_effect=remember_layout,
        ),
        patch.object(
            C209Adapter, "write_sql", autospec=True, side_effect=reconcile_only
        ) as writes,
        patch.object(
            _loader_replies, "stop_loaders", wraps=_loader_replies.stop_loaders
        ) as stops,
        start_resident_staging(owners, address) as residents,
    ):
        assert len(layouts) == 2
        writes.assert_not_called()
        child = residents[0].staging.child
        assert child is residents[1].staging.child
        for index, (project, owner, resident, prior, layout) in enumerate(
            zip(
                projects, owners, residents, predecessors, layouts, strict=True
            )
        ):
            before = reader_for(owner, "before")
            catalog = retained_objects(before)
            prior_carriers = before(
                "carriers",
                "SELECT filepath, filename, header, content "
                "FROM anechoic_loader.stg_atoms WHERE valid_from = 1 ORDER BY filepath",
            )
            settle(
                project,
                owner,
                resident,
                predecessor=prior,
                layout=layout,
                version=12 if index == 0 else 11,
            )
            after = reader_for(owner, "after")
            assert retained_objects(after) == catalog
            assert (
                after(
                    "carriers",
                    "SELECT filepath, filename, header, content "
                    "FROM anechoic_loader.stg_atoms WHERE valid_from = 1 ORDER BY filepath",
                )
                == prior_carriers
            )
        assert writes.call_count == 2
    assert stops.call_count == 2
    for resident in residents:
        reply = resident.stop()
        assert reply is not None and reply.removal is not None, reply
        assert resident.readiness is None
    assert not address.exists() and child.process.returncode == 0
    assert server._process is not None and server._process.poll() is not None
    assert [
        (info.st_dev, info.st_ino)
        for info in (path.stat() for path in targets)
    ] == pins
    assert not list(state.rglob("*.duckdb"))


def check(startup):
    """Check shared staging across two Projects.

    Scope exit stops only the remaining peer before tearing down the child.
    """
    with TemporaryDirectory(prefix="c201-resident-", dir="/tmp") as temporary:
        root = Path(temporary).resolve()
        projects = tuple(root / name for name in ("one", "two"))
        for project in projects:
            control = project / "_anechoic_anechoic"
            control.mkdir(parents=True)
            copy2(ROOT_CARRIER, project)
            copy2(STUDIO_CARRIER, control)
        settings = root / "settings.toml"
        settings.write_text(
            "enabled_projects = "
            + json.dumps([str(p) for p in projects])
            + "\n",
            encoding="utf-8",
        )
        state = root / "state"
        state.mkdir(mode=0o700)
        selected = discover_enabled_projects(settings)
        owners, running = startup.prepare_projects(
            selected, state, resident_staging=True
        )
        address = state / "c211.sock"
        with (
            running,
            patch.object(
                _loader_replies,
                "stop_loaders",
                wraps=_loader_replies.stop_loaders,
            ) as stops,
        ):
            with start_resident_staging(owners, address) as (one, two):
                child = one.staging.child
                assert (
                    child is two.staging.child
                    and one.staging.writer_id != two.staging.writer_id
                )
                first = settle(projects[0], owners[0], one)
                second = settle(projects[1], owners[1], two)
                first_tools = check_tool_binding(
                    projects[0], owners[0], one, first
                )
                second_tools = check_tool_binding(
                    projects[1], owners[1], two, second
                )
                check_resident_services(
                    state,
                    (one, two),
                    (first_tools, second_tools),
                    (first, second),
                )
                first_query, second_query = (
                    first_tools.query,
                    second_tools.query,
                )
                assert first_query is not None and second_query is not None
                assert (
                    first.database_commit.commit_id
                    != second.database_commit.commit_id
                )
                stopped = one.stop()
                assert stopped is not None and stopped.removal is not None, (
                    stopped
                )
                assert one.stop() is stopped and one.readiness is None
                stops.assert_called_once()
                assert child.process.poll() is None and address.is_socket()
                assert two.readiness == second
                assert (
                    first_query.invoke("after-stop", {"sql": "SELECT 1"})[0]
                    == 503
                )
                assert (
                    second_query.invoke(
                        "peer-still-ready", {"sql": "SELECT 1"}
                    )[0]
                    == 200
                )
                check_readback(owners[1], projects[1], second)
            assert stops.call_count == 2
            stopped = two.stop()
            assert stopped is not None and stopped.removal is not None, stopped
            assert stops.call_count == 2 and two.readiness is None
            assert not address.exists() and child.process.returncode == 0
        assert all(
            (project / ".anechoic_runtime/project.duckdb").is_file()
            for project in projects
        )
        assert not list(state.rglob("*.duckdb"))
        check_reopen(
            startup, projects, selected, root / "reopen", (first, second)
        )
        check_uncorrelated_publication(startup, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    startup = replace(
        installed(args.package.resolve(strict=True)),
        binary=args.binary.resolve(strict=True),
    )
    check(startup)
    print(
        "PASS two packaged Projects reached resident Ready fresh and reopened on the same files; "
        "retained history, new publication, and clean stop verified"
    )


if __name__ == "__main__":
    main()
