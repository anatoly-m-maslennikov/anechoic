from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from studio_atoms import atoms, by_id, ready_review_atoms


class StudioAtomScope(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"ANECHOIC_STUDIO_INCLUDE_DRAFTS": "0"}))
        storage = TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)
        self.active = self.write("_SWE/AN-S-1-SWE-DECISION--active.md", "active")
        self.draft = self.write("01_draft/AN-S-2@1-draft-SWE-DECISION--draft.md", "draft")
        self.write("09_archived/AN-S-3@1-SWE-DECISION--archive.md", "archived")
        self.write("_SWE/AN-S-4-SWE-DECISION--misfiled.md", "draft")

    def write(self, relative, status, *, version=1, replaces=None):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        identifier = "-".join(path.name.split("-")[:3]).partition("@")[0]
        relations = f"relations:\n  IS_REPLACEMENT_FOR:\n  - {replaces}\n" if replaces else ""
        path.write_text(f"---\natom_id: {identifier}\nstate:\n  status: {status}\n  version: {version}\n"
                        f"{relations}---\n\n## Summary\n\nTest\n")
        return path

    def test_default_uses_declared_active_status(self):
        with patch.dict(os.environ, {"ANECHOIC_STUDIO_INCLUDE_DRAFTS": "0"}):
            self.assertEqual(atoms(self.root), [self.active])
            self.assertEqual(by_id(self.root, ["AN-S-1"]), [self.active])
            with self.assertRaisesRegex(ValueError, "AN-S-2: expected one selected Studio Spec"):
                by_id(self.root, ["AN-S-2"])

    def test_authoring_review_has_explicit_draft_access(self):
        with patch.dict(os.environ, {"ANECHOIC_STUDIO_INCLUDE_DRAFTS": "1"}):
            self.assertEqual(by_id(self.root, ["AN-S-1", "AN-S-2"]), [self.active, self.draft])

    def write_ready(self, *, replaces="AN-S-1@1"):
        return self.write("02_ready/AN-S-1-SWE-DECISION--active.md", "ready", version=2, replaces=replaces)

    def test_ready_review_replaces_exact_active_and_excludes_draft_and_unrelated_ready(self):
        ready = self.write_ready()
        kept = self.write("_SWE/AN-S-5-SWE-DECISION--kept.md", "active")
        self.write("02_ready/AN-S-5-SWE-DECISION--kept.md", "ready", version=2, replaces="AN-S-5@1")
        self.assertEqual(ready_review_atoms(self.root, [("AN-S-1@2", "AN-S-1@1")]), sorted([ready, kept]))
        self.assertEqual(atoms(self.root), sorted([self.active, kept]))

    def test_ready_review_rejects_other_ready_claimant_even_if_not_explicit(self):
        self.write_ready()
        self.write("other/02_ready/AN-S-6-SWE-DECISION--conflict.md", "ready", version=2, replaces="AN-S-1@1")
        with self.assertRaisesRegex(ValueError, "found 2"):
            ready_review_atoms(self.root, [("AN-S-1@2", "AN-S-1@1")])

    def legacy_header(self, path):
        raw = path.read_text()
        for canonical, legacy in (
            ("atom_id:", "Atom ID:"), ("state:", "State:"),
            ("status:", "Status:"), ("version:", "Version:"),
            ("relations:", "Relations:"),
        ):
            raw = raw.replace(canonical, legacy)
        path.write_text(raw)

    def test_ready_review_reads_legacy_identity_and_relation_keys(self):
        ready = self.write_ready()
        for path in (self.active, ready):
            self.legacy_header(path)
        self.assertEqual(ready_review_atoms(self.root, [("AN-S-1@2", "AN-S-1@1")]), [ready])

    def test_ready_review_rejects_legacy_competing_claim(self):
        self.write_ready()
        conflict = self.write("other/02_ready/AN-S-6-SWE-DECISION--conflict.md", "ready", version=2, replaces="AN-S-1@1")
        self.legacy_header(conflict)
        with self.assertRaisesRegex(ValueError, "found 2"):
            ready_review_atoms(self.root, [("AN-S-1@2", "AN-S-1@1")])

    def test_ready_review_rejects_wrong_or_missing_replacement(self):
        pairs = [("AN-S-1@2", "AN-S-1@1")]
        with self.assertRaisesRegex(ValueError, "found 0"):
            ready_review_atoms(self.root, pairs)
        self.write_ready(replaces="AN-S-1@3")
        with self.assertRaisesRegex(ValueError, "expected IS_REPLACEMENT_FOR to name only AN-S-1@1"):
            ready_review_atoms(self.root, pairs)

    def test_ready_review_rejects_same_id_carrier_in_an_unrelated_directory(self):
        self.write("other/02_ready/AN-S-1-SWE-DECISION--active.md", "ready", version=2, replaces="AN-S-1@1")
        with self.assertRaisesRegex(ValueError, "unrelated to the Active carrier location"):
            ready_review_atoms(self.root, [("AN-S-1@2", "AN-S-1@1")])

    def test_ready_review_cannot_use_draft_opt_in(self):
        with (patch.dict(os.environ, {"ANECHOIC_STUDIO_INCLUDE_DRAFTS": "1"}),
              self.assertRaisesRegex(ValueError, "cannot be combined with Draft")):
            ready_review_atoms(self.root, [("AN-S-1@2", "AN-S-1@1")])

    def test_resolution_rejects_ambiguous_active_identity(self):
        self.write("other/_SWE/AN-S-1-SWE-DECISION--duplicate.md", "active")
        with self.assertRaisesRegex(ValueError, "AN-S-1: expected one selected Studio Spec, found 2"):
            by_id(self.root, ["AN-S-1"])
