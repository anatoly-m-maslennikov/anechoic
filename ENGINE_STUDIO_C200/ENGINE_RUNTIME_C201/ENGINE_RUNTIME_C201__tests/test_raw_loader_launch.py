"""Exercise private C201/C211 raw admission on disposable native C202."""

import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    BatchAdmissionContext,
    C209Adapter,
)
from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import Scope
from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.ANECHOIC_LOADER_C211__tests.c211_process import (
    _ddl,
    _running_server,
)
from .._live_admission import BoundProjectAdmission, _AdapterCredential
from .._loader_launch import launch_loader, project_launch_row
from .._loader_replies import RawStart
from .._resident_staging import ResidentStaging
from ..project_discovery import ProjectSelection
from ..startup_grants import (
    _FreshProjectBinding,
    _plan_shared_startup_grants,
    _ProjectGrants,
)


@pytest.mark.skipif(
    not os.environ.get("C211_TEST_C202"), reason="requires native C202"
)
def test_c201_launch_correlates_raw_start_and_rejects_stale_predecessor():
    binary = Path(os.environ["C211_TEST_C202"]).resolve(strict=True)
    with TemporaryDirectory(prefix="raw-wire-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        project = root / "project"
        control, declaration = project / "control", project / "project.md"
        control.mkdir(parents=True)
        declaration.write_text("not in raw C211 inventory")
        body = "\r\n## Summary\r\nFrom resident child\r\n"
        (control / "AN-S-1.md").write_bytes(
            ("---\r\nid: test\r\n---\r\n" + body).encode()
        )
        (control / "ignored.md").write_text("wrong prefix")
        selection = ProjectSelection(
            project, control, declaration, "selection", "AN-", "a" * 64
        )
        scope = Scope("AN", "studio", str(uuid4()))
        database, socket = root / "project.duckdb", root / "db.sock"
        config, (plan,) = _plan_shared_startup_grants(
            (_FreshProjectBinding(database, scope, raw_staging=True),),
            resident_staging=True,
        )
        assert isinstance(plan, _ProjectGrants)
        assert plan.checkpoint_read is not None
        checkpoint = plan.checkpoint_read
        setup, single, batch = plan.loader.statements
        assert isinstance(batch, BatchAdmissionContext)
        assert isinstance(setup, BatchAdmissionContext)
        credential = _AdapterCredential(
            socket,
            scope.instance_id,
            "C209",
            plan.adapter_bearer,
            (
                "create_database",
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        )
        admission = BoundProjectAdmission(
            project,
            control,
            database,
            scope,
            socket,
            config["server_instance"],
            plan.adapter_bearer,
            plan.create,
            plan.loader.opening,
            single,
            batch,
            lambda: None,
            "fixture",
            declaration,
        )
        row = project_launch_row(
            selection,
            admission,
            checkpoint=checkpoint,
            probe_local_versions=True,
        )
        assert row["project_declaration"] is None and "projection" not in row
        with pytest.raises(ValueError, match="Checkpoint read grant differs"):
            project_launch_row(
                selection,
                admission,
                checkpoint=replace(
                    checkpoint, opening=plan.projection_read.opening
                ),
            )

        grantfile = root / "grants.json"
        fd = os.open(grantfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(config, stream)

        def adapter(context):
            return C209Adapter(
                socket,
                context,
                credential=credential,
                server_instance=admission.server_instance,
            )

        binding = {
            "scope": vars(scope),
            "anechoic_folder": str(control),
            "manifest": selection.manifest_sha256,
            "database": plan.loader.opening.database,
            "storage_id": plan.storage_id,
            "server_instance": admission.server_instance,
            "watcher_id": "watcher",
            "anechoic_roots": [str(control)],
            "project_declaration": None,
        }

        def stage(launch_id, attempt, generation, predecessor):
            roster = {
                "launch_id": launch_id,
                "watcher_id": "watcher",
                "c202_socket": str(socket),
                "server_instance": admission.server_instance,
                "projects": [row],
            }
            with launch_loader(root / "loader.sock", roster) as child:
                resident = ResidentStaging(child, binding, child.writer_ids[0])
                result = resident.start(
                    attempt, generation, raw=RawStart(predecessor)
                )
                assert result.registration_settlement == "confirmed", result
                removed = resident.stop(attempt + "-stop")
                assert removed is not None and removed.removal is not None, (
                    removed
                )
                return result

        with _running_server(binary, root, socket, grantfile):
            adapter(plan.create).provision_database("create")
            installer = adapter(plan.loader.opening)
            handle = installer.open_write("install-open")
            installer.write_sql(
                handle,
                "install",
                "install",
                batch_context=setup,
                statements=[
                    ("CREATE SCHEMA anechoic_loader", []),
                    (_ddl("AN-S-5855"), []),
                    *(
                        (_ddl(atom, ready=True), [])
                        for atom in ("AN-S-5853", "AN-S-5865", "AN-S-5935")
                    ),
                ],
            )
            cold = stage("launch-cold", "cold", "g1", None)
            assert cold.stage is not None, cold.error
            stale = stage("launch-stale", "stale", "bad", None)
            assert (
                stale.error is not None
                and stale.error["code"] == "stale_checkpoint_predecessor"
            )
            assert stale.confirmed_effects == ()
            warm = stage("launch-warm", "warm", "g2", "g1")
            assert warm.stage is not None, warm.error
            read = adapter(checkpoint.opening)
            handle = read.open_read("inspect-read")
            (read_grant,) = checkpoint.statements

            def rows(sql):
                return read.read_sql(
                    handle, uuid4().hex, sql, context=read_grant
                )["data"]["rows"]

            assert rows(
                "SELECT attempt_id FROM anechoic_loader.stg_ops_load_attempts ORDER BY generation_no"
            ) == [["cold"], ["warm"]]
            assert rows(
                "SELECT filename,content,valid_from,valid_until FROM anechoic_loader.stg_atoms"
            ) == [["AN-S-1.md", body, 1, None]]
