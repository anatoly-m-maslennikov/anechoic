"""Focused checks of fixed-path packaged preflight and Engine C202 ownership."""

import json
import os
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from pydantic import BaseModel

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import C209Adapter
from ...LIBRARIES.schema_setup.declarations import owner_catalog
from ...LIBRARIES.schema_setup.schema_setup__shared import OwnerCatalog
from ...PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
    PublishedLayout,
)
from .. import (
    _atomic_resident,
    _c202_process,
    _loader_replies,
    _resident_staging,
    packaged_admission,
)
from .._atomic_resident import (
    AtomicPublication,
    AtomicResidentProject,
    ForegroundStartupError,
)
from .._loader_launch import LoaderChild, project_launch_row
from ..packaged_admission import (
    InstalledStartup,
    PackagedProject,
    RetainedStartupUnavailable,
)
from ..project_discovery import ProjectSelection
from .native_fixture import ATOM_ROOT

_NATIVE_BINARY = os.environ.get("C201_TEST_C202_BINARY")


class _VerifiedImage(BaseModel):
    basis: str
    recheck: Callable[[], None]


class _StartupModelImage(_VerifiedImage):
    document: dict[str, list[dict[str, str]]]


class _StartupProjection(BaseModel):
    project: str
    runtime: str
    instance_id: str
    database: str
    storage_id: str
    server_instance: str
    declaration: str
    model: str
    artifact: str

    def loader_grant(self):
        return {"model": self.model, "artifact": self.artifact}


class PackagedSharedStartupTests(TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        root = Path(scratch).resolve()
        self.state = root / "state"
        self.state.mkdir(mode=0o700)
        self.binary = root / "c202"
        self.binary.touch()
        image = ImageBasis(
            root / "model",
            root / "package",
            root / "lean",
            root / "formal",
            root / "rules",
        )
        self.startup = InstalledStartup(
            self.binary,
            image,
            *(Mock(spec=OwnerCatalog, basis="test-schema") for _ in range(3)),
        )
        self.enterContext(
            patch.object(
                ImageBasis,
                "verify",
                return_value=_VerifiedImage(
                    basis="test-model", recheck=Mock()
                ),
            )
        )
        self.selections = tuple(
            self._project(root / name) for name in ("one", "two")
        )

    @staticmethod
    def _project(root):
        control = root / "_anechoic_project"
        control.mkdir(parents=True)
        declaration = root / "AN-S-1-SWE-PROJECT_DECLARATION--project.md"
        declaration.touch()
        return ProjectSelection(
            root, control, declaration, root.name, "AN", "0" * 64
        )

    def test_shared_health_and_project_stop_or_loss_do_not_relaunch(self):
        with (
            patch.object(_c202_process, "launch") as launch,
            patch.object(_c202_process, "await_health") as health,
        ):
            child = launch.return_value
            child.poll.return_value = None
            (a, b), running = self.startup.prepare_projects(
                self.selections, self.state
            )
            assert isinstance(a, PackagedProject) and isinstance(
                b, PackagedProject
            )
            launch.assert_not_called()
            grants_path = self.state / "c202-grants.json"
            config = json.loads(grants_path.read_text(encoding="utf-8"))
            self.assertEqual(
                list(self.state.rglob("*grants.json")), [grants_path]
            )
            self.assertEqual(S_IMODE(grants_path.stat().st_mode), 0o600)
            self.assertEqual(
                a.admission.server_instance, b.admission.server_instance
            )
            self.assertEqual(a.admission.socket_path, b.admission.socket_path)
            self.assertEqual(
                a.admission.server_instance, config["server_instance"]
            )
            for selected, owner in zip(self.selections, (a, b), strict=True):
                target = selected.root / ".anechoic_runtime/project.duckdb"
                self.assertEqual(owner.admission.database_path, target)
                self.assertTrue(target.parent.is_dir())
                self.assertFalse(target.exists())
                row = project_launch_row(selected, owner.admission)
                self.assertEqual(row["manifest"], selected.manifest_sha256)
                self.assertEqual(
                    row["project_declaration"], str(selected.declaration)
                )
                self.assertEqual(row["opening"], vars(owner.admission.writer))
                self.assertEqual(row["batch"], vars(owner.admission.batch))
            with self.assertRaisesRegex(
                ValueError, "differs from startup admission"
            ):
                project_launch_row(self.selections[1], a.admission)
            self.assertEqual(list(self.state.iterdir()), [grants_path])
            for key in ("path", "instance_id", "storage_id", "bearer"):
                self.assertEqual(
                    len({row[key] for row in config["create_database"]}), 2
                )
            with self.assertRaises(_c202_process.ServerUnavailable):
                b._alive()
            with running as server:
                health.assert_called_once()
                self.assertEqual(
                    health.call_args.args[:3],
                    (
                        child,
                        a.admission.socket_path,
                        a.admission.server_instance,
                    ),
                )
                resident_a, resident_b = (
                    AtomicResidentProject(
                        owner,
                        Mock(),
                        {},
                        startup_id="fixture",
                        startup_reader=None,
                    )
                    for owner in (a, b)
                )
                for resident in (resident_a, resident_b):
                    resident.staging.stop.return_value = None
                ready_a, ready_b = (
                    Mock(spec=AtomicPublication),
                    Mock(spec=AtomicPublication),
                )
                resident_a._publication, resident_b._publication = (
                    ready_a,
                    ready_b,
                )
                self.assertIs(resident_a.readiness, ready_a)
                self.assertIs(resident_b.readiness, ready_b)
                resident_a.stop()
                self.assertIsNone(resident_a.readiness)
                self.assertIs(resident_b.readiness, ready_b)
                child.terminate.assert_not_called()
                child.poll.return_value = 1
                with self.assertRaises(_c202_process.ServerUnavailable):
                    server.require_ready()
                self.assertIsNone(resident_b.readiness)
                resident_b.stop()
            launch.assert_called_once()
            child.terminate.assert_not_called()
            child.wait.assert_called_once()

    def test_duplicate_selection_fails_before_allocating_project_state(self):
        same = (self.selections[0], self.selections[0])
        with self.assertRaisesRegex(
            ValueError, "distinct exact Project selections"
        ):
            self.startup.prepare_projects(same, self.state)
        self.assertEqual(list(self.state.iterdir()), [])

    def test_second_bad_binding_fails_before_config_or_launch(self):
        self.selections[1].declaration.unlink()
        with (
            patch.object(_c202_process, "launch") as launch,
            self.assertRaisesRegex(
                ValueError, "canonical Project Declaration"
            ),
        ):
            self.startup.prepare_projects(self.selections, self.state)
        launch.assert_not_called()
        self.assertFalse((self.state / "c202-grants.json").exists())

    @staticmethod
    def _retained(selected):
        target = selected.root / ".anechoic_runtime/project.duckdb"
        target.parent.mkdir()
        target.write_bytes(b"retained database fixture")
        return target

    def test_mixed_preflight_uses_only_pinned_ro_grants_on_retained_path(self):
        target = self._retained(self.selections[0])
        pin = target.stat()
        (retained, fresh), running = self.startup.prepare_projects(
            self.selections, self.state
        )
        assert isinstance(retained, packaged_admission._RetainedProject)
        config = json.loads((self.state / "c202-grants.json").read_bytes())
        self.assertEqual(
            [r["path"] for r in config["create_database"]],
            [str(fresh.admission.database_path)],
        )
        opened = [
            r for r in config["open_database"] if r["path"] == str(target)
        ]
        self.assertEqual(
            {r["original_component"] for r in opened}, {"C211", "C217", "C213"}
        )
        self.assertEqual(len(opened), 3)
        for row in opened:
            self.assertEqual(row["mode"], "RO")
            self.assertEqual(
                row["expected_file_identity"],
                {"device": pin.st_dev, "inode": pin.st_ino},
            )
            self.assertEqual(
                row["instance_id"], retained.admission.scope.instance_id
            )
        reads = [
            r
            for r in config["execute_query"]
            if r["instance_id"] == retained.admission.scope.instance_id
        ]
        self.assertEqual(len(reads), 3)
        for row in opened:
            (read,) = [
                r
                for r in reads
                if r["open_authority_ref"] == row["authority_ref"]
            ]
            self.assertEqual(
                read["original_component"], row["original_component"]
            )
            self.assertEqual(
                (read["operation"], read["mode"]), ("read_sql", "RO")
            )
        with (
            patch.object(_c202_process, "launch") as launch,
            patch.object(_c202_process, "await_health"),
            patch.object(packaged_admission, "verify_retained_basis") as basis,
            patch.object(
                packaged_admission, "verify_retained_projection_layout"
            ) as layout,
        ):
            launch.return_value.poll.return_value = None
            layout.side_effect = lambda *a, **k: basis.assert_called_once()
            with running:
                self.assertIsNone(retained.readiness)
                with self.assertRaisesRegex(
                    RetainedStartupUnavailable, "resident C211"
                ):
                    retained.start_selected()
                self.assertIsNone(retained.readiness)
                layout.assert_called_once_with(
                    basis.return_value,
                    basis.call_args.args[1],
                    self.startup.image,
                    self.startup.projector,
                    self.startup.projector.basis,
                    project_config=True,
                )
                with self.assertRaisesRegex(RuntimeError, "single-use"):
                    retained.start_selected()
            basis.assert_called_once()
        self.assertEqual(target.read_bytes(), b"retained database fixture")

    def test_mixed_resident_roster_uses_only_issued_pinned_retained_grants(
        self,
    ):
        target = self._retained(self.selections[0])
        pin = target.stat()
        (retained, fresh), running = self.startup.prepare_projects(
            self.selections, self.state, resident_staging=True
        )
        assert isinstance(
            retained, packaged_admission._ResidentRetainedProject
        )
        assert isinstance(fresh, PackagedProject)
        config = json.loads((self.state / "c202-grants.json").read_bytes())
        self.assertEqual(
            [row["path"] for row in config["create_database"]],
            [str(fresh.admission.database_path)],
        )
        opened = {
            (row["original_component"], row["mode"]): row
            for row in config["open_database"]
            if row["path"] == str(target)
        }
        statements = {
            (
                row["original_component"],
                row["mode"],
                row["operation"],
                row.get("internal_batch", False),
            ): row["open_authority_ref"]
            for row in config["execute_query"]
            if row["instance_id"] == retained.admission.scope.instance_id
        }
        expected = {
            ("C211", "RO", "read_sql", False),
            ("C217", "RO", "read_sql", False),
            ("C213", "RO", "read_sql", False),
            ("C201", "RO", "read_sql", False),
            ("C211", "RW", "load_anechoic", False),
            ("C211", "RW", "load_anechoic", True),
            ("C217", "RW", "publish_atoms_and_relations", True),
        }
        self.assertEqual(statements.keys(), expected)
        self.assertEqual(
            opened.keys(), {(owner, mode) for owner, mode, _, _ in expected}
        )
        for row in opened.values():
            self.assertEqual(
                row["expected_file_identity"],
                {"device": pin.st_dev, "inode": pin.st_ino},
            )
        for (owner, mode, _, _), ref in statements.items():
            self.assertEqual(opened[owner, mode]["authority_ref"], ref)
        for project in (retained, fresh):
            (opening,) = [
                row
                for row in config["open_database"]
                if row["instance_id"] == project.admission.scope.instance_id
                and row["original_component"] == "C201"
            ]
            (query,) = [
                row
                for row in config["execute_query"]
                if row["instance_id"] == project.admission.scope.instance_id
                and row["original_component"] == "C201"
            ]
            self.assertEqual(
                (opening["operation"], opening["mode"]), ("open_read", "RO")
            )
            self.assertEqual(
                (query["operation"], query["mode"]), ("read_sql", "RO")
            )
            self.assertEqual(
                query["open_authority_ref"], opening["authority_ref"]
            )

        layout = PublishedLayout("definition", "table", "view")
        fresh_row = project_launch_row(self.selections[1], fresh.admission)
        with (
            patch.object(_c202_process, "launch") as launch_db,
            patch.object(_c202_process, "await_health"),
            patch.object(packaged_admission, "verify_retained_basis") as basis,
            patch.object(
                packaged_admission,
                "verify_retained_projection_layout",
                return_value=layout,
            ) as verify_layout,
            patch.object(
                fresh,
                "prepare_resident_loader",
                return_value=(fresh_row, None),
            ),
            patch.object(_resident_staging, "launch_loader") as launch_loader,
        ):
            launch_db.return_value.poll.return_value = None
            launch_loader.return_value.__enter__.return_value = Mock(
                spec=LoaderChild,
                writer_ids=("retained-writer", "fresh-writer"),
            )

            def check_before_launch(*_):
                verify_layout.assert_called_once()
                basis.assert_called_once()
                return launch_loader.return_value

            launch_loader.side_effect = check_before_launch
            with (
                running,
                _resident_staging.start_resident_staging(
                    (retained, fresh), self.state / "c211.sock"
                ) as (one, two),
            ):
                self.assertIs(one._retained_layout, layout)
                self.assertIsNone(two._retained_layout)
                roster = launch_loader.call_args.args[1]
                self.assertEqual(
                    roster["projects"],
                    [
                        project_launch_row(
                            self.selections[0], retained.admission
                        ),
                        fresh_row,
                    ],
                )
                self.assertEqual(
                    one.staging.binding["project_declaration"],
                    str(self.selections[0].declaration),
                )
                self.assertEqual(
                    one.staging.binding["server_instance"],
                    config["server_instance"],
                )
        self.assertEqual(target.read_bytes(), b"retained database fixture")

    @skipUnless(
        _NATIVE_BINARY, "Set C201_TEST_C202_BINARY to the native C202 binary"
    )
    def test_atomic_startup_reads_once_opened_c201_port_on_fresh_and_reopen(
        self,
    ):
        assert _NATIVE_BINARY is not None
        binary = Path(_NATIVE_BINARY).resolve(strict=True)
        image = self.startup.image
        document = {"templates": [{"id": "startup-reader-fixture"}]}
        model = json.dumps(document).encode()
        image.model.write_bytes(model)
        verified = _StartupModelImage(
            basis=sha256(model).hexdigest(), document=document, recheck=Mock()
        )
        artifact = "a" * 64
        startup = replace(
            self.startup,
            binary=binary,
            loader=owner_catalog(ATOM_ROOT, "C211"),
            projector=owner_catalog(ATOM_ROOT, "C217"),
            model=owner_catalog(ATOM_ROOT, "C213"),
            structure=owner_catalog(ATOM_ROOT, "C214", regular_canon=True),
        )

        def projection_fixture(
            image, catalog, *, adapter, reader, context, declaration, **_
        ):
            return _StartupProjection(
                project=reader.project,
                runtime=reader.runtime,
                instance_id=reader.instance_id,
                database=reader.database,
                storage_id=reader.storage_id,
                server_instance=adapter._server_instance,
                declaration=declaration,
                model=verified.basis,
                artifact=artifact,
            )

        native_open = C209Adapter.open_read
        opened = []

        def track_open(adapter, invocation):
            connection = native_open(adapter, invocation)
            if connection.original_component == "C201":
                opened.append(connection)
            return connection

        def run_branch(state, *, fresh):
            (owner,), running = startup.prepare_projects(
                self.selections[:1], state, resident_staging=True
            )
            with (
                running,
                patch.object(_atomic_resident, "launch_loader") as launch,
                patch.object(
                    _loader_replies,
                    "_start_loaders",
                    return_value=_loader_replies.LoaderStart(
                        None,
                        None,
                        {"code": "start_not_dispatched"},
                        not_dispatched=True,
                    ),
                ) as start,
                patch.object(
                    _atomic_resident,
                    "read_foreground",
                    wraps=_atomic_resident.read_foreground,
                ) as read,
            ):
                child = Mock(spec=LoaderChild, writer_ids=("fixture-writer",))
                child.process = Mock()
                child.process.poll.return_value = None
                launch.return_value.__enter__.return_value = child
                before = len(opened)
                with _atomic_resident.atomic_resident_projects(
                    (owner,), state / "c211.sock"
                ) as (resident,):
                    self.assertEqual(len(opened), before + 1)
                    with self.assertRaisesRegex(
                        ForegroundStartupError, "start_not_dispatched"
                    ):
                        resident.start()
                    self.assertFalse(
                        resident._read_startup_foreground("foreground-tick-1")
                    )
                    self.assertFalse(
                        resident._read_startup_foreground("foreground-tick-2")
                    )
                    self.assertEqual(len(opened), before + 1)
                    self.assertEqual(read.call_count, 2)
                    _, handle, grant, _, expected = read.call_args.args
                    self.assertIs(handle, opened[-1])
                    self.assertEqual(handle.mode, "RO")
                    self.assertEqual(
                        (grant.original_component, grant.operation),
                        ("C201", "read_sql"),
                    )
                    roster = launch.call_args.args[1]
                    self.assertEqual(expected.startup_id, roster["launch_id"])
                    self.assertEqual(
                        (expected.attempt_id, expected.generation),
                        start.call_args.args[2:4],
                    )
                    self.assertNotEqual(
                        expected.startup_id, expected.attempt_id
                    )
                    self.assertEqual(
                        (expected.model_sha256, expected.artifact_sha256),
                        (verified.basis, artifact),
                    )
                    self.assertIsNone(resident.readiness)
                    if fresh:
                        assert isinstance(owner, PackagedProject)
                        assert owner._tool_grants is not None
                        packaged_admission.open_schema(
                            owner._adapter,
                            owner._tool_grants[0],
                            startup.structure,
                            "fixture-C214",
                        )
            return owner.admission.database_path.stat().st_ino

        reopen = self.state.parent / "reopen"
        reopen.mkdir(mode=0o700)
        with (
            patch.object(ImageBasis, "verify", return_value=verified),
            patch.object(
                packaged_admission,
                "prepare_packaged_atomic_projection",
                side_effect=projection_fixture,
            ),
            patch.object(C209Adapter, "open_read", track_open),
        ):
            self.assertEqual(
                run_branch(self.state, fresh=True),
                run_branch(reopen, fresh=False),
            )

    def test_retained_basis_refusal_does_not_verify_layout_or_retry(self):
        target = self._retained(self.selections[0])
        (retained,), running = self.startup.prepare_projects(
            self.selections[:1], self.state
        )
        assert isinstance(retained, packaged_admission._RetainedProject)
        with (
            patch.object(_c202_process, "launch") as launch,
            patch.object(_c202_process, "await_health"),
            patch.object(
                packaged_admission,
                "verify_retained_basis",
                side_effect=ValueError("wrong committed Model"),
            ) as basis,
            patch.object(
                packaged_admission, "verify_retained_projection_layout"
            ) as layout,
        ):
            launch.return_value.poll.return_value = None
            with running:
                with self.assertRaisesRegex(
                    ValueError, "wrong committed Model"
                ):
                    retained.start_selected()
                with self.assertRaisesRegex(RuntimeError, "single-use"):
                    retained.start_selected()
                self.assertIsNone(retained.readiness)
            basis.assert_called_once()
            layout.assert_not_called()
        self.assertEqual(target.read_bytes(), b"retained database fixture")

    def test_resident_layout_refusal_never_launches_c211_or_retries_preflight(
        self,
    ):
        self._retained(self.selections[0])
        (retained,), running = self.startup.prepare_projects(
            self.selections[:1], self.state, resident_staging=True
        )
        assert isinstance(
            retained, packaged_admission._ResidentRetainedProject
        )
        with (
            patch.object(_c202_process, "launch") as launch_db,
            patch.object(_c202_process, "await_health"),
            patch.object(packaged_admission, "verify_retained_basis") as basis,
            patch.object(
                packaged_admission,
                "verify_retained_projection_layout",
                side_effect=ValueError("unexpected retained layout"),
            ) as verify_layout,
            patch.object(_resident_staging, "launch_loader") as launch_loader,
            running,
        ):
            launch_db.return_value.poll.return_value = None
            for error in ("unexpected retained layout", "single-use"):
                with (
                    self.assertRaisesRegex((ValueError, RuntimeError), error),
                    _resident_staging.start_resident_staging(
                        (retained,), self.state / "c211.sock"
                    ),
                ):
                    self.fail("Refused retained preflight started C211")
            basis.assert_called_once()
            verify_layout.assert_called_once()
            launch_loader.assert_not_called()

    def test_shared_retained_inode_is_refused_before_issuing_grants(self):
        target = self._retained(self.selections[0])
        alias = self.selections[1].root / ".anechoic_runtime/project.duckdb"
        alias.parent.mkdir()
        alias.hardlink_to(target)
        with self.assertRaisesRegex(ValueError, "distinct database files"):
            self.startup.prepare_projects(self.selections, self.state)
        self.assertEqual(list(self.state.iterdir()), [])

    def test_refused_health_stops_server_once_without_retry(self):
        with (
            patch.object(_c202_process, "launch") as launch,
            patch.object(
                _c202_process,
                "await_health",
                side_effect=_c202_process.ServerUnavailable("wrong instance"),
            ) as health,
        ):
            child = launch.return_value
            child.poll.return_value = None
            _, running = self.startup.prepare_projects(
                self.selections, self.state
            )
            with (
                self.assertRaisesRegex(
                    _c202_process.ServerUnavailable, "wrong instance"
                ),
                running,
            ):
                self.fail("Refused health reached Project startup")
            launch.assert_called_once()
            health.assert_called_once()
            child.terminate.assert_called_once()
            child.wait.assert_called_once()
