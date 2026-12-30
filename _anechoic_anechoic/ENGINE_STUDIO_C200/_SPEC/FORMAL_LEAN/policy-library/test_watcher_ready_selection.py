"""Verify the exact watcher Ready selection without invoking Lean or the gate."""

from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from unittest import TestCase

from studio_atoms import STUDIO, atoms, frontmatter, revision
from watcher_ready_review import PREDECESSORS, selected


class WatcherReadySelectionTests(TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.root = Path(temp)
        self.ready = {ref: self.copy(path) for ref, path in selected().items()}
        self.active = {}
        wanted = set(PREDECESSORS.values()) - {None}
        for path in atoms():
            ref = revision(path, frontmatter(path))
            if ref in wanted:
                self.active[ref] = self.copy(path)

    def copy(self, source):
        target = self.root / source.relative_to(STUDIO)
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(source, target)
        return target

    def test_exact_lineage_including_new_and_renamed_carriers(self):
        self.assertEqual(selected(self.root), self.ready)

    def test_wrong_current_active_revision(self):
        path = self.active["AN-S-5308@14"]
        path.write_text(
            path.read_text().replace("  version: 14\n", "  version: 13\n", 1)
        )
        with self.assertRaisesRegex(
            ValueError, "no exact current Active predecessor AN-S-5308@14"
        ):
            selected(self.root)

    def test_new_carrier_with_an_unexpected_active_predecessor(self):
        ready = self.ready["AN-S-5935@1"]
        active = ready.parent.parent / "_SWE" / ready.name
        active.parent.mkdir(exist_ok=True)
        active.write_text(
            ready.read_text().replace(
                "  status: ready\n", "  status: active\n", 1
            )
        )
        with self.assertRaisesRegex(
            ValueError, "first Ready revision must have no Active predecessor"
        ):
            selected(self.root)

    def test_changed_bytes_are_refused_even_with_the_same_revision(self):
        path = self.ready["AN-S-5931@2"]
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(
            ValueError, "no longer matches the reviewed bytes"
        ):
            selected(self.root)
