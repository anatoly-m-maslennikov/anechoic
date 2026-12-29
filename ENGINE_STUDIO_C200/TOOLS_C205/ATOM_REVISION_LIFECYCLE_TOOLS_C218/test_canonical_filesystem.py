"""Set C218_CANONICAL_PACKAGE to test against the shipped Canonical pair."""

import os
import shutil
import unittest
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic.dataclasses import dataclass

from . import decision_files__shared
from .ATOM_FILE_READER.atom_file_reader__shared import AtomFileReader
from .ATOM_FILE_WRITER.atom_file_writer__shared import AtomFileWriter
from .decision_files__shared import bind_canonical_tools
from .decision_requests import CHANGE_STATUS, CREATE_UPDATE
from .filesystem_placement import NativePlacement, ScopedAtomReader
from .guarded_writer import GuardedWriter

_REPO = Path(__file__).resolve().parents[3]
_CONTROL = "_anechoic_anechoic"
_ROOT = "AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"
_ENGINE = Path("ENGINE_STUDIO_C200")
_LOADERS = _ENGINE / "SOURCE_LOADERS_C203"
_OWNER = _LOADERS / "ANECHOIC_LOADER_C211"
_TIER_ONE = "01_TIER_1_ARCHITECTURE"
_DECLARATIONS = (
    Path(_TIER_ONE, "AN-S-5307-SWE-COMPONENT_DECLARATION--declare-studio.md"),
    _ENGINE
    / _TIER_ONE
    / "AN-S-5310-SWE-COMPONENT_DECLARATION--declare-source-loaders.md",
    _LOADERS
    / _TIER_ONE
    / "AN-S-5318-SWE-COMPONENT_DECLARATION--declare-anechoic-loader.md",
)
_CREATE = {
    "header": {
        "atom_family": "SPEC",
        "container": {"component": "C211"},
        "tier": 2,
        "context": {"template": "decision", "viewpoint": "SWE"},
    },
    "summary": "A filesystem decision",
    "content": "## Decision\n\nUse the native resolver.\n\n## Details\n\nThis is a disposable authoring check.\n",
}
_PACKAGE = os.environ.get("C218_CANONICAL_PACKAGE")


@dataclass(frozen=True)
class _Selection:
    root: Path
    control: Path
    declaration: Path
    manifest_sha256: str
    prefix: str = "AN"
    identity: str = "C00"


@dataclass(frozen=True)
class _Admission:
    project_root: Path
    control_root: Path
    project_declaration: Path


@dataclass(frozen=True)
class _Owner:
    admission: _Admission


@dataclass(frozen=True)
class _TestImage:
    effective_project_model: bool = False

    def verify(self):
        return "test pair"


class CanonicalFilesystem(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve(strict=True)
        self.control = self.root / _CONTROL
        self.component = self.control / _OWNER
        self.component.mkdir(parents=True)
        declaration = self.root / _ROOT
        shutil.copyfile(_REPO / _ROOT, declaration)
        for relative in _DECLARATIONS:
            source = _REPO / _CONTROL / relative
            destination = self.control / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        self.selection = _Selection(
            self.root,
            self.control,
            declaration,
            sha256(declaration.read_bytes()).hexdigest(),
        )
        self.owner = _Owner(_Admission(self.root, self.control, declaration))
        self.image = _TestImage()

    def placement(self, component="C211"):
        return (
            NativePlacement(self.selection, ScopedAtomReader(self.selection))
            .resolve(component)
            .path
        )

    def test_native_directory_is_not_declaration_parent(self):
        self.assertEqual(self.placement("C00"), self.control)
        self.assertEqual(self.placement("C211"), self.component)
        self.assertNotEqual(
            self.placement(), (self.control / _DECLARATIONS[-1]).parent
        )

    def test_duplicate_empty_or_non_directory_child_is_not_ignored(self):
        alternate = self.component.with_name("SECOND_C211")
        alternate.mkdir()
        with self.assertRaisesRegex(
            ValueError, "one real direct Component directory"
        ):
            self.placement()
        alternate.rmdir()
        alternate.symlink_to(self.component, target_is_directory=True)
        with self.assertRaisesRegex(
            ValueError, "one real direct Component directory"
        ):
            self.placement()
        self.assertEqual(self.placement("C203"), self.component.parent)

    def test_duplicate_declaration_refuses_before_choosing_valid_path(self):
        source = self.control / _DECLARATIONS[-1]
        wrong_bucket = self.component.parent / "_SWE"
        wrong_bucket.mkdir()
        shutil.copyfile(source, wrong_bucket / source.name)
        with self.assertRaisesRegex(
            ValueError, "one Active declaration for C211"
        ):
            self.placement()

    def test_changed_directory_under_guard_never_dispatches(self):
        port = bind_canonical_tools(self.selection, self.owner, self.image)
        self.assertIs(port.owner, self.owner)

        def replace_directory(*_):
            self.component.rename(self.component.with_name("former-directory"))
            self.component.mkdir()

        with (
            patch.object(
                port._model, "validate", side_effect=replace_directory
            ),
            self.assertRaisesRegex(ValueError, "changed before dispatch"),
        ):
            port.invoke(CREATE_UPDATE, _CREATE)
        self.assertFalse((self.component / "01_draft").exists())
        self.assertFalse(
            (
                self.component.with_name("former-directory") / "01_draft"
            ).exists()
        )

    def test_directory_swap_at_writer_traversal_never_redirects_effect(self):
        port = bind_canonical_tools(self.selection, self.owner, self.image)
        create = GuardedWriter.create

        def swap_then_create(writer, *args):
            self.component.rename(self.component.with_name("former-directory"))
            self.component.mkdir()
            return create(writer, *args)

        with (
            patch.object(port._model, "validate"),
            patch.object(GuardedWriter, "create", swap_then_create),
            self.assertRaisesRegex(ValueError, "changed at dispatch"),
        ):
            port.invoke(CREATE_UPDATE, _CREATE)
        self.assertFalse((self.component / "01_draft").exists())
        self.assertFalse(
            (
                self.component.with_name("former-directory") / "01_draft"
            ).exists()
        )

    def test_exact_root_and_canonical_image_are_required(self):
        with self.assertRaisesRegex(ValueError, "shipped Canonical"):
            bind_canonical_tools(self.selection, self.owner, _TestImage(True))
        wrong = _Selection(
            self.root,
            self.control,
            self.root / "wrong.md",
            self.selection.manifest_sha256,
        )
        with self.assertRaisesRegex(ValueError, "exact admitted"):
            bind_canonical_tools(wrong, self.owner, self.image)

    @unittest.skipUnless(
        _PACKAGE, "set C218_CANONICAL_PACKAGE to run the real Canonical pair"
    )
    def test_four_real_file_effects_with_history_and_companion(self):
        from ...PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
            ImageBasis,
        )

        assert _PACKAGE is not None
        pkg = Path(_PACKAGE).resolve(strict=True)
        image = ImageBasis(
            pkg / "model.json",
            pkg / "model-package",
            pkg / "lean/bin/lean",
            pkg / "formal-package",
            pkg / "rule-package",
        )
        port = bind_canonical_tools(self.selection, self.owner, image)
        created_at = datetime(2024, 1, 1, tzinfo=UTC)
        with patch.object(decision_files__shared, "datetime") as clock:
            clock.now.return_value = created_at
            first = port.invoke(CREATE_UPDATE, _CREATE)["source"]
        assert isinstance(first, dict)
        atom_id = first["atom_id"]
        draft = self.root / first["path"]
        self.assertEqual(draft.parent, self.component / "01_draft")
        self.assertEqual(first["ref_id"], f"{atom_id}@1-draft")
        asset = draft.with_suffix("") / "attachment.bin"
        asset.parent.mkdir()
        asset.write_bytes(b"owned companion")
        self._edit_draft(port, first, draft, created_at)
        self.assertEqual(asset.read_bytes(), b"owned companion")
        result = port.invoke(
            CHANGE_STATUS,
            {"atom_id": atom_id, "version": 1, "target_status": "ready"},
        )
        self.assertEqual(result, {"ref_id": f"{atom_id}@1"})
        self.assertFalse(draft.exists())
        self.assertFalse(asset.exists())
        (ready,) = (self.component / "02_ready").glob("*.md")
        self.assertEqual(
            (ready.with_suffix("") / asset.name).read_bytes(),
            b"owned companion",
        )
        ready_bytes = ready.read_bytes()

        archived = (
            self.component
            / "09_archived"
            / f"{atom_id}@6-SWE-DECISION--a-filesystem-decision.md"
        )
        archived.parent.mkdir()
        carrier = AtomFileReader(self.root, "AN").read(ready)
        archived_bytes = AtomFileWriter.encode(
            {
                **carrier.header,
                "state": {
                    **carrier.header["state"],
                    "version": 6,
                    "status": "archived",
                },
            },
            carrier.content,
        )
        archived.write_bytes(archived_bytes)
        revision = port.invoke(CREATE_UPDATE, {"atom_id": result["ref_id"]})[
            "source"
        ]
        assert isinstance(revision, dict)
        self.assertEqual(revision["ref_id"], f"{atom_id}@7-draft")
        self.assertEqual(ready.read_bytes(), ready_bytes)
        self.assertEqual(archived.read_bytes(), archived_bytes)
        revision_file = self.root / revision["path"]
        revision_bytes = revision_file.read_bytes()
        copied = port.invoke(
            CREATE_UPDATE, {"atom_id": revision["ref_id"], "copy": True}
        )["source"]
        assert isinstance(copied, dict)
        self.assertNotEqual(copied["atom_id"], atom_id)
        self.assertEqual(copied["version"], 1)
        self.assertEqual(revision_file.read_bytes(), revision_bytes)
        self.assertEqual(
            (self.root / copied["path"]).parent, self.component / "01_draft"
        )

        promoted = port.invoke(
            CHANGE_STATUS,
            {"atom_id": atom_id, "version": 7, "target_status": "ready"},
        )
        self.assertEqual(promoted, {"ref_id": f"{atom_id}@7"})
        new_ready = AtomFileReader(self.root, "AN").read(ready)
        self.assertEqual(new_ready.header["state"]["version"], 7)
        self.assertFalse(revision_file.exists())
        self.assertFalse((ready.with_suffix("") / asset.name).exists())
        (archived_first,) = (self.component / "09_archived").glob(
            f"{atom_id}@1-*.md"
        )
        self.assertEqual(
            (archived_first.with_suffix("") / asset.name).read_bytes(),
            b"owned companion",
        )
        self.assertEqual(archived.read_bytes(), archived_bytes)
        self.assertEqual(
            port.invoke(
                CHANGE_STATUS, {"atom_id": atom_id, "target_status": "active"}
            ),
            {"ref_id": f"{atom_id}@7"},
        )
        (active,) = (self.component / "_SWE").glob(f"{atom_id}-*.md")
        self.assertIn(b"status: active", active.read_bytes())
        next_revision = port.invoke(CREATE_UPDATE, {"atom_id": atom_id})[
            "source"
        ]
        assert isinstance(next_revision, dict)
        self.assertEqual(next_revision["ref_id"], f"{atom_id}@8-draft")

    def _edit_draft(self, port, first, draft, created_at):
        """Confirm the exact Draft changes in place with a new update marker."""
        marker = created_at.isoformat()
        edit = {
            "atom_id": first["ref_id"],
            "edit": True,
            "expected_updated_at": marker,
            "content": first["content"] + "\nA guarded Draft edit.\n",
        }
        result = port.invoke(CREATE_UPDATE, edit)["source"]
        self.assertEqual(result["path"], first["path"])
        self.assertEqual(result["ref_id"], first["ref_id"])
        self.assertNotEqual(result["updated_at"], marker)
        self.assertEqual(
            AtomFileReader(self.root, "AN")
            .read(draft)
            .header["state"]["updated_at"],
            result["updated_at"],
        )
        self.assertIn(b"A guarded Draft edit.", draft.read_bytes())
        with self.assertRaisesRegex(ValueError, "changed after it was read"):
            port.invoke(CREATE_UPDATE, edit)
