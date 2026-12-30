import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from watchdog.events import (
    DirCreatedEvent,
    FileCreatedEvent,
    FileModifiedEvent,
    FileMovedEvent,
    FileSystemEvent,
)
from watchdog.observers.api import BaseObserver, EventEmitter

from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210 import file_adapter__shared
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._capture import (
    capture_carriers,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    Change,
    Scope,
    StagedAtom,
    WatcherAdmission,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._watcher import (
    ObservedBatch,
    ProjectWatcher,
)


class _IdleEmitter(EventEmitter):
    def run(self) -> None:
        self.stopped_event.wait()


class _ControlledObserver(BaseObserver):
    def run(self) -> None:
        self.stopped_event.wait()

    def deliver(
        self, directory: Path, recursive: bool, event: FileSystemEvent
    ) -> None:
        (watch,) = (
            emitter.watch
            for emitter in self.emitters
            if emitter.watch.path == str(directory)
            and emitter.watch.is_recursive == recursive
        )
        self.event_queue.put((event, watch))
        self.dispatch_events(self.event_queue)

    def scheduled(self) -> set[tuple[str, bool]]:
        return {
            (emitter.watch.path, emitter.watch.is_recursive)
            for emitter in self.emitters
        }


class ProjectWatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.a = self.base / "a" / ".anechoic"
        self.b = self.base / "b" / ".anechoic"
        for root in (self.a, self.b):
            root.mkdir(parents=True)
        self.declaration = self.a.parent / "declaration.md"
        self.declaration.touch()
        self.admit_a = self.admission(
            "A", self.a, declaration=self.declaration
        )
        self.admit_b = self.admission("B", self.b)
        self.backend = _ControlledObserver(_IdleEmitter)
        factory = self.enterContext(
            patch.object(
                file_adapter__shared, "Observer", return_value=self.backend
            )
        )
        self.watcher = ProjectWatcher("studio-watcher")
        self.addCleanup(self.watcher.close)
        factory.assert_called_once_with()

    @staticmethod
    def admission(
        project: str, *roots: Path, declaration: Path | None = None
    ) -> WatcherAdmission:
        return WatcherAdmission(
            Scope(project, "runtime-" + project, "instance-" + project),
            "studio-watcher",
            tuple(map(str, roots)),
            None if declaration is None else str(declaration),
        )

    def test_raw_nested_coverage_is_refused_before_scheduling(self) -> None:
        self.watcher.register(self.admit_a)
        before = self.backend.scheduled()
        nested = self.a / "nested"
        nested.mkdir()
        with self.assertRaisesRegex(ValueError, "watch coverage overlaps"):
            self.watcher.register(
                self.admission("nested", nested), checkpointed=True
            )
        self.assertEqual(self.backend.scheduled(), before)
        neighbor = self.a.with_name(self.a.name + "-peer")
        neighbor.mkdir()
        self.watcher.register(
            self.admission("neighbor", neighbor), checkpointed=True
        )
        self.assertIn((str(neighbor), True), self.backend.scheduled())

    def test_exact_declaration_and_raw_path(self) -> None:
        a = self.watcher.register(self.admit_a)
        b = self.watcher.register(self.admit_b)
        self.assertEqual(
            self.backend.scheduled(),
            {
                (str(self.a), True),
                (str(self.a.parent), False),
                (str(self.b), True),
            },
        )
        for path in (
            self.declaration.parent / "sibling.md",
            self.declaration / "child.md",
        ):
            self.backend.deliver(
                self.a.parent, False, FileCreatedEvent(os.fsencode(path))
            )
        self.backend.deliver(
            self.a.parent,
            False,
            FileModifiedEvent(os.fsencode(self.declaration)),
        )
        self.backend.deliver(
            self.a,
            True,
            DirCreatedEvent(os.fsencode(self.a / "not-a-carrier.md")),
        )
        raw = os.fsencode(self.b) + b"/bad-\xff.md"
        self.backend.deliver(self.b, True, FileCreatedEvent(raw))
        self.assertEqual(
            self.watcher.drain(),
            (
                ObservedBatch(a, (Change("changed", str(self.declaration)),)),
                ObservedBatch(b, (Change("created", os.fsdecode(raw)),)),
            ),
        )

    def test_remove_fences_queued_events_and_does_not_stop_peer(self) -> None:
        a = self.watcher.register(self.admit_a)
        b = self.watcher.register(self.admit_b)
        self.backend.deliver(
            self.a, True, FileCreatedEvent(str(self.a / "old.md"))
        )
        self.backend.deliver(
            self.a.parent, False, FileModifiedEvent(str(self.declaration))
        )
        before, after = str(self.b / "queued.md"), str(self.b / "after.md")
        self.backend.deliver(
            self.b, True, FileMovedEvent(str(self.a / "moved.md"), before)
        )
        self.watcher.remove(a)
        self.assertEqual(self.backend.scheduled(), {(str(self.b), True)})
        self.assertTrue(self.backend.is_alive())
        self.backend.deliver(self.b, True, FileCreatedEvent(after))
        new_a = self.watcher.register(self.admit_a)
        with self.assertRaises(KeyError):
            self.watcher.remove(a)
        self.assertIsNot(new_a, a)
        fresh = str(self.a / "fresh.md")
        self.backend.deliver(self.a, True, FileCreatedEvent(fresh))
        self.assertEqual(
            self.watcher.drain(),
            (
                ObservedBatch(
                    b, (Change("created", before), Change("created", after))
                ),
                ObservedBatch(new_a, (Change("created", fresh),)),
            ),
        )

    def test_move_within_and_between_projects_and_out_of_exact_slot(
        self,
    ) -> None:
        additional = self.a.parent / "additional"
        additional.mkdir()
        a = self.watcher.register(
            self.admission(
                "A", self.a, additional, declaration=self.declaration
            )
        )
        b = self.watcher.register(self.admit_b)
        internal_from, internal_to = (
            str(self.a / "one.md"),
            str(additional / "one.md"),
        )
        peer_from, peer_to = str(self.a / "two.md"), str(self.b / "two.md")
        self.backend.deliver(self.a, True, FileModifiedEvent(peer_from))
        self.backend.deliver(
            self.a, True, FileMovedEvent(internal_from, internal_to)
        )
        self.backend.deliver(self.a, True, FileMovedEvent(peer_from, peer_to))
        self.backend.deliver(self.b, True, FileMovedEvent(peer_from, peer_to))
        became_carrier = str(self.b / "three.md")
        self.backend.deliver(
            self.a,
            True,
            FileMovedEvent(str(self.a / "three.tmp"), became_carrier),
        )
        self.backend.deliver(
            self.a.parent,
            False,
            FileMovedEvent(
                str(self.declaration),
                str(self.declaration.with_name("sibling.md")),
            ),
        )
        self.assertEqual(
            self.watcher.drain(),
            (
                ObservedBatch(
                    a,
                    (
                        Change("renamed", internal_from, internal_to),
                        Change("removed", peer_from),
                        Change("removed", str(self.declaration)),
                    ),
                ),
                ObservedBatch(
                    b,
                    (
                        Change("created", peer_to),
                        Change("created", became_carrier),
                    ),
                ),
            ),
        )

    def test_update_then_move_captures_final_destination_once(self) -> None:
        a = self.watcher.register(self.admit_a)
        draft, ready = self.a / "draft.md", self.a / "ready.md"
        draft.write_text(
            """---
atom_family: SPEC
atom_id: AN-S-12
container: {component: C14}
tier: 1
context: {template: decision, viewpoint: SPEC}
state: {status: ready, version: 1}
---

## Summary

Move completed
""",
            encoding="utf-8",
        )
        self.backend.deliver(self.a, True, FileModifiedEvent(str(draft)))
        draft.rename(ready)
        self.backend.deliver(
            self.a, True, FileMovedEvent(str(draft), str(ready))
        )
        (batch,) = self.watcher.drain()
        self.assertEqual(
            batch,
            ObservedBatch(a, (Change("renamed", str(draft), str(ready)),)),
        )
        reads = []

        def read(path):
            reads.append(path)
            return Path(path).read_bytes()

        result = capture_carriers(batch, read)
        self.assertEqual(reads, [str(ready)])
        (captured,) = result.changes
        self.assertIsInstance(captured.carrier, StagedAtom)

    def test_move_chain_keeps_the_unsuperseded_sides(self) -> None:
        a = self.watcher.register(self.admit_a)
        first, middle, last = (
            str(self.a / name) for name in ("a.md", "b.md", "c.md")
        )
        self.backend.deliver(self.a, True, FileMovedEvent(first, middle))
        self.backend.deliver(self.a, True, FileMovedEvent(middle, last))
        self.backend.deliver(self.a, True, FileCreatedEvent(first))
        self.assertEqual(
            self.watcher.drain(),
            (
                ObservedBatch(
                    a,
                    (
                        Change("renamed", middle, last),
                        Change("created", first),
                    ),
                ),
            ),
        )

    def test_ambiguous_effect_does_not_become_admitted_on_removal(
        self,
    ) -> None:
        a = self.watcher.register(self.admission("A", self.base))
        b = self.watcher.register(self.admit_b)
        path = str(self.b / "ambiguous.md")
        self.backend.deliver(self.base, True, FileCreatedEvent(path))
        self.backend.deliver(self.b, True, FileCreatedEvent(path))
        self.watcher.remove(b)
        self.assertEqual(self.watcher.drain(), ())
        self.backend.deliver(self.base, True, FileCreatedEvent(path))
        self.assertEqual(
            self.watcher.drain(),
            (ObservedBatch(a, (Change("created", path),)),),
        )

    def test_partial_schedule_failure_does_not_rollback_or_activate(
        self,
    ) -> None:
        self.watcher.register(self.admit_b)
        failing = self.admission("A", self.a, self.a.parent / "missing")
        with self.assertRaises(FileNotFoundError):
            self.watcher.register(failing)
        self.assertEqual(
            self.backend.scheduled(),
            {(str(self.a), True), (str(self.b), True)},
        )
        self.backend.deliver(
            self.a, True, FileCreatedEvent(str(self.a / "unconfirmed.md"))
        )
        self.assertEqual(self.watcher.drain(), ())
        with self.assertRaises(ValueError):
            self.watcher.register(self.admit_a)

    def test_unschedule_error_is_terminal_and_fences_registration(
        self,
    ) -> None:
        a = self.watcher.register(self.admit_a)
        b = self.watcher.register(self.admit_b)
        queued = str(self.a / "queued.md")
        self.backend.deliver(self.a, True, FileCreatedEvent(queued))
        with patch.object(
            self.backend, "unschedule", side_effect=OSError("detach failed")
        ) as unschedule:
            with self.assertRaisesRegex(OSError, "detach failed"):
                self.watcher.remove(a)
            with self.assertRaises(KeyError):
                self.watcher.remove(a)
            unschedule.assert_called_once()
        self.backend.deliver(self.a, True, FileModifiedEvent(queued))
        peer = str(self.b / "peer.md")
        self.backend.deliver(self.b, True, FileCreatedEvent(peer))
        self.assertEqual(
            self.watcher.drain(),
            (ObservedBatch(b, (Change("created", peer),)),),
        )


if __name__ == "__main__":
    unittest.main()
