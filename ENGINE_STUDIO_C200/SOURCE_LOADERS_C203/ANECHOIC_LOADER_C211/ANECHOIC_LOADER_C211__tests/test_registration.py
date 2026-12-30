"""Set C211_TEST_C202 to a native C202 binary to run the owner-local tests."""

import json
import os
import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import pytest
from c211_process import check
from pydantic import BaseModel
from test_project_watcher import _ControlledObserver, _IdleEmitter
from watchdog.events import (
    DirCreatedEvent,
    DirDeletedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
)

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    DatabaseNotDispatched,
)
from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210 import file_adapter__shared
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211 import (
    _registration,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._atomic_launch import (
    AtomicProjectionGrant,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_endpoints import (
    LoaderEndpoints,
    RemovalEvidence,
    StartExpectation,
    project_binding,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_socket import (
    LoaderSocketServer,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_wire import (
    dispatch,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    Change,
    CommitReceipt,
    Scope,
    WatcherAdmission,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._watcher import (
    ObservedBatch,
    ProjectWatcher,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.test_support.native_commit_relay__pub import (
    DropRelay,
)


@unittest.skipUnless(
    os.getenv("C211_TEST_C202"), "Set C211_TEST_C202 for native staging"
)
class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.binary = Path(os.environ["C211_TEST_C202"]).resolve(strict=True)
        self.backend = _ControlledObserver(_IdleEmitter)
        self.observer = self.enterContext(
            patch.object(
                file_adapter__shared, "Observer", return_value=self.backend
            )
        )
        self.watcher = ProjectWatcher("shared-watcher")
        self.addCleanup(self.watcher.close)
        ids = iter(("one", "two", "three", "four", "five"))
        self.owner = _registration.ProjectRegistrations(
            self.watcher, _new_id=ids.__next__
        )

    @staticmethod
    def project(root, scope, adapter, writer, statement, batch, server):
        control = root / ".anechoic"
        control.mkdir()
        second = root / "extra"
        second.mkdir()
        declaration = root / "project.md"
        for path in (
            control / "a.md",
            second / "b.md",
            declaration,
            root / "sibling.md",
        ):
            path.write_text(
                "---\nid: test\n---\n## Summary\nTest\n", encoding="utf-8"
            )
        return _registration.AdmittedProject(
            str(control),
            "manifest-" + scope.project,
            WatcherAdmission(
                scope,
                "shared-watcher",
                (str(second), str(control)),
                str(declaration),
            ),
            server,
            adapter,
            writer,
            statement,
            batch,
        )

    def test_raw_resident_restores_checkpoint_and_reconciles_folder_events(
        self,
    ):
        def case(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
            *,
            checkpoint_reader,
        ):
            control = root / "control"
            control.mkdir()
            body = "\r\n## Summary\r\nRaw body\r\n"
            carrier = control / "AN-S-1.md"
            carrier.write_bytes(("---\r\nid: test\r\n---\r\n" + body).encode())
            (control / "ignored.md").write_text("not a candidate")
            project = _registration.AdmittedProject(
                str(control),
                "manifest",
                WatcherAdmission(scope, "shared-watcher", (str(control),)),
                server,
                adapter,
                writer,
                statement,
                batch,
                checkpoint_reader=checkpoint_reader,
            )
            cold = self.owner.start(project, "cold", "g1")
            assert cold.staging.result is not None, cold.staging.error
            assert rows(
                "SELECT valid_from,valid_until,content FROM anechoic_loader.stg_atoms"
            ) == [[1, None, body]]
            self.owner.remove(cold.registration, "remove-cold")
            warm_owner = _registration.ProjectRegistrations(self.watcher)
            with patch.object(
                file_adapter__shared.ReadContext,
                "read",
                side_effect=AssertionError("unchanged body reread"),
            ) as read:
                warm = warm_owner.start(project, "warm", "g2")
                assert warm.staging.result is not None, warm.staging.error
                assert warm.staging.result.request.previous_generation == "g1"
                folder = control / "empty"
                folder.mkdir()
                self.backend.deliver(
                    control, True, DirCreatedEvent(str(folder))
                )
                (update,) = warm_owner.drain()
                assert isinstance(
                    update.outcome, _registration.PipelineReply
                ), update.outcome
                assert update.outcome.result is not None, update.outcome.error
                read.assert_not_called()
            assert rows(
                "SELECT path,entry_kind,changed_generation FROM anechoic_loader.stg_watch_checkpoint ORDER BY path"
            ) == [
                [".", "folder", 3],
                ["AN-S-1.md", "file", 1],
                ["empty", "folder", 3],
            ]
            assert rows(
                "SELECT valid_from,valid_until,content FROM anechoic_loader.stg_atoms"
            ) == [[1, None, body]]
            warm_owner.remove(warm.registration, "remove-warm")
            control.rename(root / "old-control")
            control.mkdir()
            new_body = body.replace("Raw body", "Replacement root")
            carrier.write_bytes(
                ("---\r\nid: test\r\n---\r\n" + new_body).encode()
            )
            replacement = _registration.ProjectRegistrations(
                self.watcher
            ).start(project, "replace", "g4")
            assert replacement.staging.result is not None, (
                replacement.staging.error
            )
            assert rows(
                "SELECT path FROM anechoic_loader.stg_watch_checkpoint ORDER BY path"
            ) == [["."], ["AN-S-1.md"]]
            assert rows(
                "SELECT valid_from,valid_until,content FROM anechoic_loader.stg_atoms ORDER BY valid_from"
            ) == [[1, 4, body], [4, None, new_body]]

        check(
            self.binary,
            registration_cases=case,
            raw=True,
            project="resident-raw",
        )

    def test_raw_watcher_coalesces_loss_and_recovers_replaced_root(self):
        def case(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
            *,
            checkpoint_reader,
        ):
            control = root / "control"
            control.mkdir()
            carrier = control / "AN-S-2.md"
            project = _registration.AdmittedProject(
                str(control),
                "manifest",
                WatcherAdmission(scope, "shared-watcher", (str(control),)),
                server,
                adapter,
                writer,
                statement,
                batch,
                checkpoint_reader=checkpoint_reader,
            )

            def write(summary):
                carrier.write_text(
                    f"---\nid: test\n---\n## Summary\n{summary}\n"
                )

            def hint():
                self.backend.deliver(
                    control, True, FileModifiedEvent(str(carrier))
                )

            def commit(outcome):
                assert isinstance(outcome, _registration.PipelineReply), (
                    outcome
                )
                assert outcome.result is not None, outcome.error
                return outcome.result.request

            write("before")
            with patch.object(self.watcher, "_queue_limit", 1):
                owner = _registration.ProjectRegistrations(self.watcher)
                started = owner.start(project, "cold-loss", "g1")
                commit(started.staging)
                write("overflow")
                for _ in range(3):
                    hint()
                (reconciled,) = owner.drain()
                request = commit(reconciled.outcome)
                assert (
                    request.previous_generation == "g1" and request.reconcile
                )
                assert owner.drain() == ()
                assert rows(
                    "SELECT changed_generation FROM anechoic_loader.stg_watch_checkpoint WHERE path='.'"
                ) == [[2]]

                write("superseded")
                hint()
                read = file_adapter__shared.ReadContext.read

                def invalidate(reader, path):
                    data = read(reader, path)
                    hint()
                    hint()
                    return data

                with patch.object(
                    file_adapter__shared.ReadContext, "read", invalidate
                ):
                    (refused,) = owner.drain()
                assert isinstance(
                    refused.outcome, _registration.PipelineReply
                ), refused.outcome
                assert (
                    refused.outcome.error is not None
                    and refused.outcome.error.code == "capture_superseded"
                )
                assert refused.outcome.confirmed_effects == ()
                assert rows(
                    "SELECT count(*) FROM anechoic_loader.stg_ops_load_attempts"
                ) == [[2]]
                (fresh,) = owner.drain()
                assert (
                    commit(fresh.outcome).previous_generation
                    == request.generation
                )
                assert owner.drain() == ()

                control.rename(root / "detached")
                self.backend.deliver(
                    root, False, DirDeletedEvent(str(control))
                )
                (lost,) = owner.drain()
                commit(lost.outcome)
                assert rows(
                    "SELECT count(*) FROM anechoic_loader.stg_watch_checkpoint"
                ) == [[0]]
                assert rows(
                    "SELECT count(*) FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL"
                ) == [[0]]

                control.mkdir()
                write("reappeared")
                self.backend.deliver(
                    root, False, DirCreatedEvent(str(control))
                )
                (restored,) = owner.drain()
                assert commit(restored.outcome).reconcile
                assert rows(
                    "SELECT path,changed_generation FROM anechoic_loader.stg_watch_checkpoint ORDER BY path"
                ) == [[".", 5], ["AN-S-2.md", 5]]
                assert rows(
                    "SELECT content FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL"
                ) == [["## Summary\nreappeared\n"]]
                hint()
                carrier.unlink()
                (vanished,) = owner.drain()
                commit(vanished.outcome)
                assert rows(
                    "SELECT code FROM anechoic_loader.stg_ops_ingestion_issues_atoms"
                ) == [["CARRIER_VANISHED"]]
                write("created again")
                hint()
                (again,) = owner.drain()
                commit(again.outcome)
                carrier.unlink()
                self.backend.deliver(
                    control, True, FileDeletedEvent(str(carrier))
                )
                (removed,) = owner.drain()
                commit(removed.outcome)
                assert rows(
                    "SELECT code FROM anechoic_loader.stg_ops_ingestion_issues_atoms"
                ) == [["CARRIER_VANISHED"]]
                owner.remove(started.registration, "stop-loss")

        check(
            self.binary, registration_cases=case, raw=True, project="raw-loss"
        )

    def test_raw_unreadable_subtree_does_not_drop_a_readable_peer(self):
        from contextlib import redirect_stderr
        from io import StringIO

        from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210 import (
            _file_adapter_reader_filesystem as files,
        )

        def case(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
            *,
            checkpoint_reader,
        ):
            control = root / "control"
            blocked = control / "blocked"
            peer = control / "blocked-peer" / "AN-S-2.md"
            hidden = blocked / "AN-S-1.md"
            blocked.mkdir(parents=True)
            peer.parent.mkdir()
            hidden.write_text("---\nid: test\n---\nretained history\n")
            peer.write_text("---\nid: test\n---\nvisible\n")
            project = _registration.AdmittedProject(
                str(control),
                "manifest",
                WatcherAdmission(scope, "shared-watcher", (str(control),)),
                server,
                adapter,
                writer,
                statement,
                batch,
                checkpoint_reader=checkpoint_reader,
            )
            started = self.owner.start(project, "cold", "g1")
            assert started.staging.result is not None, started.staging.error
            open_regular = files.open_regular

            def fail_subtree(path, **options):
                if path == blocked and options.get("directory"):
                    raise PermissionError("private exception detail")
                return open_regular(path, **options)

            def update(text):
                peer.write_text(f"---\nid: test\n---\n{text}\n")
                self.backend.deliver(
                    control, True, FileModifiedEvent(str(peer))
                )
                (result,) = self.owner.drain()
                assert isinstance(
                    result.outcome, _registration.PipelineReply
                ), result.outcome
                assert result.outcome.result is not None, result.outcome.error
                return result.outcome.result

            diagnostics = StringIO()
            with (
                patch.object(files, "open_regular", fail_subtree),
                redirect_stderr(diagnostics),
            ):
                result = update("visible change")
            text = diagnostics.getvalue()
            assert (
                "private exception detail" not in text
                and "visible change" not in text
            )
            observed, committed = [
                obj
                for line in text.splitlines()
                if (obj := json.loads(line))["event"] == "path_issue"
            ]
            assert (
                observed["disposition"] == "observed"
                and "commit" not in observed
            )
            assert (
                committed["disposition"] == "committed"
                and committed["commit"] == result.database_commit.commit_id
            )
            for issue in (observed, committed):
                assert (
                    issue["path"] == str(blocked)
                    and issue["code"] == "CARRIER_READ_FAILED"
                )
                assert (
                    issue["registration"] == "cold"
                    and issue["attempt"] == result.request.attempt_id
                )
            assert result.format_issues == (str(blocked),)
            assert rows(
                "SELECT filename,valid_from,valid_until,content FROM anechoic_loader.stg_atoms ORDER BY filename,valid_from"
            ) == [
                [hidden.name, 1, 2, "retained history\n"],
                [peer.name, 1, 2, "visible\n"],
                [peer.name, 2, None, "visible change\n"],
            ]
            assert rows(
                "SELECT filepath,code,message FROM anechoic_loader.stg_ops_ingestion_issues_atoms"
            ) == [
                [
                    str(blocked),
                    "CARRIER_READ_FAILED",
                    "Observed path or subtree could not be read",
                ]
            ]
            assert rows(
                "SELECT path FROM anechoic_loader.stg_watch_checkpoint ORDER BY path"
            ) == [["."], ["blocked-peer"], ["blocked-peer/AN-S-2.md"]]
            recovered = update("still draining")
            assert recovered.format_issues == ()
            assert rows(
                "SELECT filename, valid_from FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL ORDER BY filename"
            ) == [[hidden.name, 3], [peer.name, 3]]

        check(
            self.binary,
            registration_cases=case,
            raw=True,
            project="unreadable-path",
        )

    def test_loader_socket_stages_and_removes_through_declared_calls(self):
        self._check_loader_socket(inventory_error=False)

    def test_loader_socket_inventory_error_preserves_removal_receipt(self):
        self._check_loader_socket(inventory_error=True)

    def _check_loader_socket(self, *, inventory_error):
        def case(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _socket,
            _via,
            server,
        ):
            project = self.project(
                root, scope, adapter, writer, statement, batch, server
            )
            endpoints = LoaderEndpoints((project,), self.owner)
            binding = json.loads(json.dumps(asdict(project_binding(project))))
            with (
                TemporaryDirectory(dir="/tmp") as scratch,
                ThreadPoolExecutor(1) as thread,
            ):
                address = Path(scratch) / "c211.sock"
                with LoaderSocketServer(
                    address, partial(dispatch, endpoints)
                ) as service:
                    service.timeout = 3

                    def exchange(method, context):
                        future = thread.submit(service.handle_request)
                        request = {
                            "method": method,
                            "folder": project.folder,
                            "context": context,
                        }
                        with socket.socket(
                            socket.AF_UNIX, socket.SOCK_STREAM
                        ) as client:
                            client.connect(str(address))
                            client.sendall(
                                json.dumps(request).encode() + b"\n"
                            )
                            with client.makefile("rb") as stream:
                                reply = json.load(stream)
                        future.result(timeout=3)
                        return reply

                    registration = {
                        "project": binding,
                        "attempt_id": "start-1",
                    }
                    started = exchange(
                        "start_loaders",
                        {
                            **registration,
                            "foreground_generation": "generation-1",
                        },
                    )
                    self.assertEqual(set(started), {"registration", "staging"})
                    self.assertEqual(started["registration"], registration)
                    staging = started["staging"]
                    if inventory_error:
                        self.assertEqual(
                            staging,
                            {
                                "error": {
                                    "code": "read_source",
                                    "trace": None,
                                    "additional_errors": [],
                                },
                                "confirmed_effects": [],
                                "warnings": [],
                            },
                        )
                        self.assertEqual(
                            rows(
                                "SELECT count(*) FROM anechoic_loader.stg_ops_load_attempts"
                            ),
                            [[0]],
                        )
                    else:
                        self.assertNotIn("error", staging)
                        self.assertEqual(
                            staging["confirmed_effects"][-1]["transaction_id"],
                            "start-1/stage",
                        )
                    self.assertEqual(
                        rows("SELECT count(*) FROM anechoic_loader.stg_atoms"),
                        [[0 if inventory_error else 3]],
                    )
                    removal = {
                        "project": binding,
                        "registered_by": "start-1",
                        "invocation_id": "stop-1",
                    }
                    self.assertEqual(
                        exchange("stop_loaders", removal), {"removal": removal}
                    )
                    self.assertIsNone(self.owner.registered(scope))

        if inventory_error:
            self.enterContext(
                patch.object(
                    _registration.FileCapture,
                    "initial_paths",
                    side_effect=OSError("Source inventory unavailable"),
                )
            )
        check(self.binary, registration_cases=case, project="wire")

    def test_foreground_and_failed_peer_are_separate_registrations(self):
        def first(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
        ):
            a = self.project(
                root, scope, adapter, writer, statement, batch, server
            )
            with self.assertRaisesRegex(ValueError, "issued C211 writer"):
                self.owner.start(
                    replace(a, server_instance="foreign"), "a1", "ga"
                )
            self.assertIsNone(self.owner.registered(scope))
            self.assertEqual(self.backend.scheduled(), set())

            inventory = _registration.FileCapture.initial_paths

            def verify_order(capture):
                receipt = self.owner.registered(scope)
                assert receipt is not None
                self.assertIs(receipt.project, a)
                self.assertEqual(
                    self.backend.scheduled(),
                    {
                        (str(root), False),
                        *((r, True) for r in a.admission.roots),
                    },
                )
                with self.assertRaisesRegex(RuntimeError, "not settled"):
                    self.owner.remove(receipt, "premature")
                return inventory(capture)

            endpoint = LoaderEndpoints((a,), self.owner)
            expected = StartExpectation(project_binding(a), "a1", "ga")
            with self.assertRaisesRegex(
                ValueError, "admitted Project binding"
            ):
                endpoint.start_loaders(
                    a.folder,
                    replace(
                        expected,
                        project=replace(expected.project, manifest="other"),
                    ),
                )
            self.assertIsNone(self.owner.registered(scope))
            with patch.object(
                _registration.FileCapture, "initial_paths", verify_order
            ):
                reply = endpoint.start_loaders(a.folder, expected)
            commit = reply.staging.result
            assert commit is not None
            self.assertIs(reply.registration, self.owner.registered(scope))
            self.assertEqual(reply.registration.attempt_id, "a1")
            self.assertEqual(
                commit.request.covered_paths, a.admission.coverage
            )
            self.assertEqual(commit.request.generation, "ga")
            self.assertEqual(commit.request.phase, "foreground")
            self.assertIsNone(commit.request.previous_generation)
            paths = [
                str(root / name)
                for name in (".anechoic/a.md", "extra/b.md", "project.md")
            ]
            self.assertEqual(
                commit.request.changes,
                tuple(Change("created", p) for p in paths),
            )
            self.assertEqual(
                rows(
                    "SELECT filepath FROM anechoic_loader.stg_atoms ORDER BY filepath"
                ),
                [[path] for path in paths],
            )
            self.assertEqual(commit.database_commit.transaction_id, "a1/stage")
            self.assertEqual(
                commit.database_commit.connection_id, writer.connection_id
            )
            self.assertEqual(
                rows(
                    "SELECT attempt_id, status, generation FROM anechoic_loader.stg_ops_load_attempts"
                ),
                [["a1", "done", "ga"]],
            )

            def peer(
                root_b,
                scope_b,
                rows_b,
                adapter_b,
                writer_b,
                statement_b,
                batch_b,
                _sock_b,
                _via_b,
                server_b,
            ):
                b = self.project(
                    root_b,
                    scope_b,
                    adapter_b,
                    writer_b,
                    statement_b,
                    batch_b,
                    server_b,
                )
                declaration = root_b / "project.md"
                marker = root_b / "extra/b.md"

                def remove_after_inventory(capture):
                    proposed = inventory(capture)
                    declaration.unlink()
                    return proposed

                peers = LoaderEndpoints((a, b), self.owner)
                binding_b = project_binding(b)
                with patch.object(
                    _registration.FileCapture,
                    "initial_paths",
                    remove_after_inventory,
                ):
                    failed = peers.start_loaders(
                        b.folder, StartExpectation(binding_b, "b1", "gb")
                    )
                self.assertIs(
                    failed.registration, self.owner.registered(scope_b)
                )
                self.assertEqual(failed.registration.attempt_id, "b1")
                self.assertIsNone(failed.staging.result)
                assert failed.staging.error is not None
                self.assertEqual(failed.staging.error.code, "read_source")
                self.assertEqual(
                    [
                        effect.transaction_id
                        for effect in failed.staging.confirmed_effects
                    ],
                    ["b1/start", "b1/failed"],
                )
                self.assertEqual(
                    rows_b(
                        "SELECT status, generation FROM anechoic_loader.stg_ops_load_attempts"
                    ),
                    [["failed", None]],
                )
                with self.assertRaises(ValueError):
                    self.owner.start(b, "not-a-retry", "gb2")
                self.backend.deliver(
                    marker.parent, True, FileModifiedEvent(str(marker))
                )
                with self.assertRaises(KeyError):
                    self.owner.remove(
                        replace(failed.registration), "wrong-registration"
                    )
                with self.assertRaisesRegex(
                    ValueError, "retained registration"
                ):
                    peers.stop_loaders(
                        b.folder, RemovalEvidence(binding_b, "old-b", "stop-b")
                    )
                removed = peers.stop_loaders(
                    b.folder, RemovalEvidence(binding_b, "b1", "stop-b")
                )
                self.assertIs(removed.registration, failed.registration)
                self.assertEqual(removed.invocation_id, "stop-b")
                self.assertIsNone(self.owner.registered(scope_b))
                with self.assertRaises(KeyError):
                    self.owner.remove(failed.registration, "stop-b-again")
                self.assertTrue(self.backend.is_alive())
                self.assertEqual(
                    self.backend.scheduled(),
                    {
                        (str(root), False),
                        *((r, True) for r in a.admission.roots),
                    },
                )

            check(self.binary, registration_cases=peer, project="peer")
            self.observer.assert_called_once_with()
            self.assertIs(self.owner.registered(scope), reply.registration)
            declaration = root / "project.md"
            self.backend.deliver(
                root, False, FileModifiedEvent(str(declaration))
            )
            self.assertEqual(
                self.watcher.drain(),
                (
                    ObservedBatch(
                        reply.registration.watch,
                        (Change("changed", str(declaration)),),
                    ),
                ),
            )
            self.owner.remove(reply.registration, "stop-a")
            self.assertTrue(self.backend.is_alive())
            self.assertEqual(self.backend.scheduled(), set())

        check(self.binary, registration_cases=first)

    def edit(self, path, text):
        path.write_text(
            f"---\nid: test\n---\n## Summary\n{text}\n", encoding="utf-8"
        )
        self.backend.deliver(path.parent, True, FileModifiedEvent(str(path)))

    def test_continuous_commits_follow_each_projects_cursor(self):
        """A vanished event retires that carrier without freezing either project."""

        def first(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
        ):
            a = self.project(
                root, scope, adapter, writer, statement, batch, server
            )
            first_a = self.owner.start(a, "a1", "ga")
            self.assertIsNotNone(first_a.staging.result)
            self.assertEqual(self.owner.drain(), ())
            edited_a = root / "extra/b.md"

            def peer(
                root_b,
                scope_b,
                rows_b,
                adapter_b,
                writer_b,
                statement_b,
                batch_b,
                _sock_b,
                _via_b,
                server_b,
            ):
                b = self.project(
                    root_b,
                    scope_b,
                    adapter_b,
                    writer_b,
                    statement_b,
                    batch_b,
                    server_b,
                )
                first_b = self.owner.start(b, "b1", "gb")
                self.assertIsNotNone(first_b.staging.result)
                edited_b = root_b / "extra/b.md"
                self.edit(edited_a, "A edit")
                self.edit(edited_b, "B edit")
                outcomes = self.owner.drain()
                self.assertEqual(len(outcomes), 2)
                for staged, start, path, previous, token, reader, text in (
                    (
                        outcomes[0],
                        first_a,
                        edited_a,
                        "ga",
                        "one",
                        rows,
                        "A edit",
                    ),
                    (
                        outcomes[1],
                        first_b,
                        edited_b,
                        "gb",
                        "two",
                        rows_b,
                        "B edit",
                    ),
                ):
                    self.assertIs(staged.registration, start.registration)
                    assert isinstance(
                        staged.outcome, _registration.PipelineReply
                    )
                    committed = staged.outcome.result
                    assert committed is not None
                    admitted = staged.registration.project
                    self.assertEqual(
                        committed.request,
                        _registration.LoadRequest(
                            f"c211-attempt-{token}",
                            admitted.admission.scope,
                            "shared-watcher",
                            f"c211-generation-{token}",
                            previous,
                            "continuous",
                            admitted.admission.coverage,
                            (Change("changed", str(path)),),
                        ),
                    )
                    self.assertEqual(
                        [
                            (e.connection_id, e.transaction_id)
                            for e in staged.outcome.confirmed_effects
                        ],
                        [
                            (
                                admitted.writer.connection_id,
                                f"c211-attempt-{token}/{step}",
                            )
                            for step in ("start", "stage")
                        ],
                    )
                    self.assertEqual(
                        reader(
                            "SELECT valid_from, valid_until, json_extract_string(content, '$.Summary') "
                            "FROM anechoic_loader.stg_atoms WHERE filename = 'b.md' ORDER BY valid_from"
                        ),
                        [[1, 2, "Test"], [2, None, text]],
                    )

                self.backend.deliver(
                    edited_b.parent, True, FileModifiedEvent(str(edited_b))
                )
                edited_b.unlink()
                self.edit(edited_a, "A second edit")
                vanished_b, second_a = self.owner.drain()
                self.assertIs(vanished_b.registration, first_b.registration)
                self.assertIs(second_a.registration, first_a.registration)
                assert isinstance(
                    vanished_b.outcome, _registration.PipelineReply
                )
                vanished = vanished_b.outcome.result
                assert vanished is not None
                self.assertEqual(vanished.format_issues, (str(edited_b),))
                self.assertEqual(
                    vanished.database_commit.transaction_id,
                    "c211-attempt-three/stage",
                )
                self.assertEqual(
                    rows_b(
                        "SELECT code FROM anechoic_loader.stg_ops_ingestion_issues_atoms "
                        "WHERE attempt_id='c211-attempt-three'"
                    ),
                    [["CARRIER_VANISHED"]],
                )
                self.assertEqual(
                    rows_b(
                        "SELECT count(*) FROM anechoic_loader.stg_atoms "
                        "WHERE filepath LIKE '%/extra/b.md' AND valid_until IS NULL"
                    ),
                    [[0]],
                )
                assert isinstance(
                    second_a.outcome, _registration.PipelineReply
                )
                assert second_a.outcome.result is not None
                self.assertEqual(
                    second_a.outcome.result.request.previous_generation,
                    "c211-generation-one",
                )
                self.edit(edited_b, "fresh observation")
                (resumed,) = self.owner.drain()
                assert isinstance(resumed.outcome, _registration.PipelineReply)
                assert resumed.outcome.result is not None
                self.assertEqual(
                    resumed.outcome.result.request.previous_generation,
                    "c211-generation-three",
                )
                self.assertEqual(
                    rows_b(
                        "SELECT attempt_id, status, generation FROM anechoic_loader.stg_ops_load_attempts "
                        "ORDER BY generation_no NULLS LAST"
                    ),
                    [
                        ["b1", "done", "gb"],
                        ["c211-attempt-two", "done", "c211-generation-two"],
                        [
                            "c211-attempt-three",
                            "done",
                            "c211-generation-three",
                        ],
                        ["c211-attempt-five", "done", "c211-generation-five"],
                    ],
                )
                self.owner.remove(first_b.registration, "stop-b")

            check(self.binary, registration_cases=peer, project="peer")
            self.assertEqual(
                rows(
                    "SELECT generation FROM anechoic_loader.stg_ops_load_attempts ORDER BY generation_no"
                ),
                [["ga"], ["c211-generation-one"], ["c211-generation-four"]],
            )
            self.owner.remove(first_a.registration, "stop-a")

        check(self.binary, registration_cases=first)

    def test_confirmed_abort_reconciles_once_from_fresh_disk(self):
        def verify(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
        ):
            project = self.project(
                root, scope, adapter, writer, statement, batch, server
            )
            first = self.owner.start(project, "attempt", "gen")
            assert first.staging.result is not None
            changed, removed = root / ".anechoic/a.md", root / "extra/b.md"
            self.edit(changed, "the aborted event")
            load = _registration.load_anechoic
            with patch(
                f"{load.__module__}.stage_transaction",
                return_value=[("SELECT error('abort test')", [])],
            ):
                (aborted,) = self.owner.drain()
            assert isinstance(aborted.outcome, _registration.PipelineReply)
            assert aborted.outcome.error is not None
            self.assertEqual(aborted.outcome.error.code, "transaction_aborted")
            self.assertFalse(aborted.outcome.is_unknown)
            self.assertEqual(self.owner._work[scope].generation, "gen")

            # No further event: reconciliation must read the current disk state.
            removed.unlink()
            changed.write_text(
                "---\nid: test\n---\n## Summary\nreconciled from disk\n",
                encoding="utf-8",
            )
            (recovered,) = self.owner.drain()
            assert isinstance(recovered.outcome, _registration.PipelineReply)
            commit = recovered.outcome.result
            assert commit is not None
            self.assertTrue(commit.request.reconcile)
            self.assertEqual(commit.request.previous_generation, "gen")
            self.assertNotEqual(commit.request.attempt_id, "c211-attempt-one")
            self.assertEqual(
                rows(
                    "SELECT filename, json_extract_string(content, '$.Summary') "
                    "FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL AND filename IN ('a.md', 'b.md')"
                ),
                [["a.md", "reconciled from disk"]],
            )
            self.assertEqual(self.owner.drain(), ())

        check(self.binary, registration_cases=verify)

    def test_failed_reconciliation_is_not_retried(self):
        def verify(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
        ):
            first = self.owner.start(
                self.project(
                    root, scope, adapter, writer, statement, batch, server
                ),
                "attempt",
                "gen",
            )
            assert first.staging.result is not None
            self.edit(root / "extra/b.md", "changed")
            load = _registration.load_anechoic
            with patch(
                f"{load.__module__}.stage_transaction",
                return_value=[("SELECT error('abort test')", [])],
            ) as stage:
                self.assertEqual(len(self.owner.drain()), 1)
                self.assertEqual(len(self.owner.drain()), 1)
                self.assertEqual(self.owner.drain(), ())
                self.assertEqual(stage.call_count, 2)
            self.assertEqual(
                rows(
                    "SELECT status, count(*) FROM anechoic_loader.stg_ops_load_attempts GROUP BY status ORDER BY status"
                ),
                [["done", 1], ["failed", 2]],
            )

        check(self.binary, registration_cases=verify)

    def test_explicit_refusal_is_terminal_but_allows_removal(self):
        """Only the pre-write refusal is injected; the first stage is real."""

        def verify(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
        ):
            project = self.project(
                root, scope, adapter, writer, statement, batch, server
            )
            first = self.owner.start(project, "attempt", "gen")
            self.assertIsNotNone(first.staging.result)
            path = root / "extra/b.md"
            self.edit(path, "refused edit")
            refused = _registration.PipelineReply(
                error=_registration.LoadError("required_request_refused")
            )
            with patch.object(
                _registration, "load_anechoic", return_value=refused
            ) as dispatch:
                (staged,) = self.owner.drain()
                self.assertIs(staged.registration, first.registration)
                self.assertIs(staged.outcome, refused)
                self.edit(path, "must not replay")
                self.assertEqual(self.owner.drain(), ())
                dispatch.assert_called_once()
            self.assertEqual(self.owner._work[scope].generation, "gen")
            self.assertEqual(
                rows(
                    "SELECT status, generation FROM anechoic_loader.stg_ops_load_attempts"
                ),
                [["done", "gen"]],
            )
            self.owner.remove(first.registration, "stop")

        check(self.binary, registration_cases=verify)

    def test_uncorrelated_continuous_reply_blocks_removal_and_replay(self):
        def verify(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
        ):
            project = self.project(
                root, scope, adapter, writer, statement, batch, server
            )
            first = self.owner.start(project, "attempt", "gen")
            self.assertIsNotNone(first.staging.result)
            path = root / "extra/b.md"
            self.edit(path, "actual edit")
            stage = _registration.load_anechoic

            def foreign(*args, **kwargs):
                reply = stage(*args, **kwargs)
                commit = reply.result
                assert commit is not None
                return replace(
                    reply,
                    result=replace(
                        commit,
                        request=replace(commit.request, generation="foreign"),
                    ),
                )

            with patch.object(
                _registration, "load_anechoic", side_effect=foreign
            ) as stage_once:
                (staged,) = self.owner.drain()
                stage_once.assert_called_once()
            self.assertIs(staged.registration, first.registration)
            assert isinstance(staged.outcome, _registration.StagingUncertain)
            assert staged.outcome.observed is not None
            self.assertEqual(
                [
                    e.transaction_id
                    for e in staged.outcome.observed.confirmed_effects
                ],
                ["c211-attempt-one/start", "c211-attempt-one/stage"],
            )
            self.assertIs(self.owner.registered(scope), first.registration)
            self.assertEqual(self.owner._work[scope].generation, "gen")
            with self.assertRaisesRegex(RuntimeError, "not settled"):
                self.owner.remove(first.registration, "stop")
            self.edit(path, "must not replay")
            self.assertEqual(self.owner.drain(), ())
            self.assertEqual(
                rows(
                    "SELECT status, generation FROM anechoic_loader.stg_ops_load_attempts ORDER BY generation_no"
                ),
                [["done", "gen"], ["done", "c211-generation-one"]],
            )

        check(self.binary, registration_cases=verify)

    def test_uncertain_failure_marker_preserves_primary_and_registration(self):
        def verify(
            root,
            scope,
            rows,
            _adapter,
            _writer,
            statement,
            batch,
            sock,
            via,
            server,
        ):
            relay_path = root / "drop.sock"
            with DropRelay(
                relay_path, sock, "c211-attempt-one/failed"
            ) as relay:
                thread = threading.Thread(
                    target=relay.serve_forever,
                    kwargs={"poll_interval": 0.01},
                    daemon=True,
                )
                thread.start()
                try:
                    adapter = via(relay_path)
                    writer = adapter.open_write("relay-writer")
                    project = self.project(
                        root, scope, adapter, writer, statement, batch, server
                    )
                    first = self.owner.start(project, "attempt", "gen")
                    self.assertIsNotNone(first.staging.result)
                    path = root / "extra/b.md"
                    self.backend.deliver(
                        path.parent, True, FileModifiedEvent(str(path))
                    )
                    with patch.object(
                        file_adapter__shared.ReadContext,
                        "read",
                        side_effect=OSError("batch capture failed"),
                    ):
                        (failed,) = self.owner.drain()
                    self.assertIs(
                        self.owner.registered(scope), failed.registration
                    )
                    assert isinstance(
                        failed.outcome, _registration.PipelineReply
                    )
                    self.assertTrue(failed.outcome.is_unknown)
                    assert failed.outcome.error is not None
                    self.assertEqual(failed.outcome.error.code, "read_source")
                    self.assertEqual(
                        [e.code for e in failed.outcome.additional_errors],
                        ["commit_outcome_unknown"],
                    )
                    self.assertEqual(
                        [
                            e.transaction_id
                            for e in failed.outcome.confirmed_effects
                        ],
                        ["c211-attempt-one/start"],
                    )
                    self.assertEqual(self.owner._work[scope].generation, "gen")
                    self.edit(path, "must not replay")
                    self.assertEqual(self.owner.drain(), ())
                    with self.assertRaisesRegex(RuntimeError, "not settled"):
                        self.owner.remove(failed.registration, "stop")
                    self.assertTrue(relay.settled)
                    self.assertEqual(relay.forwards, 1)
                    self.assertEqual(relay.failures, [])
                finally:
                    relay.shutdown()
                    thread.join(timeout=5)
            self.assertEqual(
                rows(
                    "SELECT status, generation FROM anechoic_loader.stg_ops_load_attempts ORDER BY generation_no NULLS LAST"
                ),
                [["done", "gen"], ["failed", None]],
            )

        check(self.binary, registration_cases=verify)


def _fixture_projection(
    *, coverage="true", filter_rows="", foreign_generation=False, extra=()
):
    generation = (
        "?::VARCHAR || '/foreign'" if foreign_generation else "?::VARCHAR"
    )
    return AtomicProjectionGrant.decode(
        {
            "model": "0" * 64,
            "artifact": "1" * 64,
            "statements": [
                {"sql": "SELECT ?", "parameters": [{"bind": "project_path"}]},
                *extra,
                {
                    "sql": (
                        f"SELECT a.attempt_id AS attempt, {generation} AS generation, "  # noqa: S608 - fixed test fragments
                        "?::VARCHAR AS model, ?::VARCHAR AS artifact, "
                        f"{coverage} AS coverage_ok FROM anechoic_loader.stg_ops_load_attempts a "
                        f"{filter_rows} WHERE a.attempt_id = ?"
                    ),
                    "parameters": [
                        {"bind": slot}
                        for slot in (
                            "generation",
                            "model",
                            "artifact",
                            "attempt",
                        )
                    ],
                },
            ],
        }
    )


class _TestCredential(BaseModel):
    socket_path: Path
    instance_id: str
    component: str
    token: str
    operations: tuple[str, ...]


def test_atomic_stage_not_dispatched_retains_start_and_allows_exact_removal(
    tmp_path, monkeypatch
):
    root = tmp_path.resolve()
    scope = Scope("project", "runtime", "instance")
    opening = AdmissionContext(
        scope.project,
        scope.runtime,
        scope.instance_id,
        "database",
        "storage",
        "target",
        "open_write",
        "open",
        original_component="C211",
    )
    statement = replace(
        opening, operation="load_anechoic", authority_ref="statement"
    )
    batch = BatchAdmissionContext(
        **(vars(statement) | {"authority_ref": "batch"})
    )
    adapter = C209Adapter(
        root / "db.sock",
        opening,
        credential=_TestCredential(
            socket_path=root / "db.sock",
            instance_id=scope.instance_id,
            component="C209",
            token=uuid4().hex,
            operations=(
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        ),
        server_instance="server",
    )
    started = CommitReceipt("writer", "start-1/start", "native-start")
    refusal = DatabaseNotDispatched("C202 connection was not established")
    writes = []

    def call(route, request, *, effectful, verify):
        if route == "/open_database":
            assert not effectful
            reply = dict(request, connection_id=started.connection_id)
        else:
            assert route == "/execute_query" and effectful
            transaction = request["execution"]["transaction_id"]
            writes.append(transaction)
            if transaction == "start-1/stage":
                assert request["authority_ref"] == batch.authority_ref
                raise refusal
            assert transaction == started.transaction_id
            reply = {
                "invocation_id": transaction,
                "outcome": dict(asdict(started), settlement="committed"),
                "results": [None],
            }
        assert verify(reply, request)
        return reply

    monkeypatch.setattr(adapter, "_call", call)
    project = RegistrationTests.project(
        root,
        scope,
        adapter,
        adapter.open_write("open"),
        statement,
        batch,
        "server",
    )
    projection = _fixture_projection()
    project = replace(project, projection=projection, startup_id="launch")
    backend = _ControlledObserver(_IdleEmitter)
    monkeypatch.setattr(file_adapter__shared, "Observer", lambda: backend)
    watcher = ProjectWatcher("shared-watcher")
    try:
        owner = _registration.ProjectRegistrations(watcher)
        endpoints = LoaderEndpoints((project,), owner)
        binding = json.loads(json.dumps(asdict(project_binding(project))))
        registration = {"project": binding, "attempt_id": "start-1"}

        def exchange(method, context):
            reply = dispatch(
                endpoints,
                {
                    "method": method,
                    "folder": project.folder,
                    "context": context,
                },
            )
            return json.loads(json.dumps(reply))

        with patch.object(
            _registration, "_correlates", wraps=_registration._correlates
        ) as correlation:
            reply = exchange(
                "start_loaders",
                {
                    **registration,
                    "foreground_generation": "generation-1",
                    "projection": projection.identity,
                },
            )
        correlation.assert_called_once()
        observed, request, writer, basis = correlation.call_args.args
        assert observed.error is not None
        assert observed.error.code == "server_unavailable"
        assert observed.error.cause is refusal
        assert observed.confirmed_effects == (started,)
        assert observed.additional_errors == ()
        assert not observed.is_unknown
        assert reply == {
            "registration": registration,
            "staging": {
                "error": {
                    "code": "server_unavailable",
                    "trace": None,
                    "additional_errors": [],
                },
                "confirmed_effects": [asdict(started)],
                "warnings": [],
            },
        }
        unphased = _registration.LoadError(
            observed.error.code, cause=refusal, confirmed_effects=(started,)
        )
        assert not _registration._correlates(
            replace(observed, error=unphased), request, writer, basis
        )
        assert not _registration._correlates(observed, request, writer)
        assert not _registration._correlates(
            observed, request, replace(writer, connection_id="foreign"), basis
        )
        retained = owner.registered(scope)
        assert retained is not None and retained.attempt_id == "start-1"
        with pytest.raises(KeyError):
            owner.remove(replace(retained), "stop-foreign")
        path = root / "extra/b.md"
        backend.deliver(path.parent, True, FileModifiedEvent(str(path)))
        assert owner.drain() == ()
        removal = {
            "project": binding,
            "registered_by": "start-1",
            "invocation_id": "stop-1",
        }
        assert "error" in exchange(
            "stop_loaders", removal | {"registered_by": "other"}
        )
        assert exchange("stop_loaders", removal) == {"removal": removal}
        assert owner.registered(scope) is None
        assert backend.scheduled() == set()
        assert writes == ["start-1/start", "start-1/stage"]
    finally:
        watcher.close()


@pytest.mark.skipif(
    not os.environ.get("C211_TEST_C202"), reason="requires pinned native C202"
)
@pytest.mark.parametrize(
    "case",
    (
        "missing-startup",
        "blank-startup",
        "exact",
        "missing",
        "incomplete",
        "foreign-generation",
        "duplicate",
        "missing-target",
    ),
)
def test_atomic_foreground_completion_against_active_ddl(case, monkeypatch):
    backend = _ControlledObserver(_IdleEmitter)
    monkeypatch.setattr(file_adapter__shared, "Observer", lambda: backend)
    watcher = ProjectWatcher("shared-watcher")
    owner = _registration.ProjectRegistrations(watcher, _new_id=lambda: "next")

    def verify(
        root,
        scope,
        rows,
        adapter,
        writer,
        statement,
        batch,
        _sock,
        _via,
        server,
    ):
        project = RegistrationTests.project(
            root, scope, adapter, writer, statement, batch, server
        )
        projection = _fixture_projection(
            coverage="false" if case == "incomplete" else "true",
            foreign_generation=case == "foreign-generation",
            filter_rows={
                "missing": "CROSS JOIN (SELECT 1 WHERE false)",
                "duplicate": "CROSS JOIN range(2)",
            }.get(case, ""),
            extra=(
                {
                    "sql": "UPDATE anechoic_loader.stg_ops_load_attempts SET status = 'failed' WHERE attempt_id = ?",
                    "parameters": ["initial"],
                },
            )
            if case == "missing-target"
            else (),
        )
        startup = {"missing-startup": None, "blank-startup": " \t"}.get(
            case, "launch"
        )
        project = replace(
            project,
            projection=projection,
            startup_id=startup,
        )
        reply = owner.start(project, "initial", "first").staging
        marker_sql = (
            "SELECT attempt_id, status, generation, generation_no, retained, startup_id, "
            "project_id, runtime_id, instance_id, database_id, storage_id, server_instance, "
            "model_sha256, artifact_sha256, stage_transaction_id "
            "FROM anechoic_loader.stg_ops_load_attempts ORDER BY generation_no"
        )
        if case != "exact":
            assert reply.result is None and reply.error is not None
            assert rows("SELECT filepath FROM anechoic_loader.stg_atoms") == []
            if not (startup and startup.strip()):
                assert reply.error.code == "invalid_input"
                assert reply.confirmed_effects == ()
                assert rows(marker_sql) == []
            else:
                assert reply.error.code == "transaction_aborted"
                assert [r.transaction_id for r in reply.confirmed_effects] == [
                    "initial/start",
                    "initial/failed",
                ]
                assert rows(marker_sql) == [
                    ["initial", "failed", None, None, False, *([None] * 10)]
                ]
            return

        assert reply.result is not None and reply.error is None
        assert [r.transaction_id for r in reply.confirmed_effects] == [
            "initial/start",
            "initial/stage",
        ]
        initial = [
            "initial",
            "done",
            "first",
            1,
            True,
            "launch",
            scope.project,
            scope.runtime,
            scope.instance_id,
            writer.database,
            writer.storage_id,
            server,
            projection.model,
            projection.artifact,
            "initial/stage",
        ]
        assert rows(marker_sql) == [initial]
        path = root / "extra/b.md"
        backend.deliver(path.parent, True, FileModifiedEvent(str(path)))
        (continuous,) = owner.drain()
        assert isinstance(continuous.outcome, _registration.PipelineReply)
        assert (
            continuous.outcome.result is not None
            and continuous.outcome.error is None
        )
        assert rows(marker_sql) == [
            initial,
            [
                "c211-attempt-next",
                "done",
                "c211-generation-next",
                2,
                True,
                *([None] * 10),
            ],
        ]

    try:
        check(
            Path(os.environ["C211_TEST_C202"]).resolve(strict=True),
            registration_cases=verify,
        )
    finally:
        watcher.close()
