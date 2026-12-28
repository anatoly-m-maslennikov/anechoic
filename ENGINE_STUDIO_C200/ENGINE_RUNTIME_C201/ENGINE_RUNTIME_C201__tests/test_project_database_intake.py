"""Disposable controls for the C201 database target and branch snapshot."""

import errno
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ...LIBRARIES.FILE_ADAPTER_C210 import file_adapter__shared
from .._project_database_intake import (
    ProjectDatabaseIntake,
    admit_project_database,
)


class ProjectDatabaseIntakeTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.target = self.root / ".anechoic_runtime" / "project.duckdb"

    def test_absent_directory_or_file_selects_fresh_without_creating_anything(
        self,
    ):
        (self.root / "project.duckdb").write_bytes(b"not the fixed target")
        expected = ProjectDatabaseIntake(self.target, None)
        self.assertEqual(expected.branch, "fresh")
        self.assertEqual(admit_project_database(self.root), expected)
        self.assertFalse(self.target.parent.exists())
        self.target.parent.mkdir()
        self.assertEqual(admit_project_database(self.root), expected)
        self.assertEqual(list(self.target.parent.iterdir()), [])

    def test_regular_file_selects_existing_without_inspecting_database_contents(
        self,
    ):
        self.target.parent.mkdir()
        fresh = admit_project_database(self.root)
        contents = b"not a DuckDB file"
        self.target.write_bytes(contents)
        existing = admit_project_database(self.root)
        info = self.target.stat()
        identity = file_adapter__shared.ProjectDatabaseFileIdentity(
            info.st_dev, info.st_ino
        )
        self.assertEqual(existing.target, self.target)
        self.assertEqual(existing.branch, "existing")
        self.assertEqual(existing.expected_file_identity, identity)
        self.assertEqual(fresh, ProjectDatabaseIntake(self.target, None))
        self.assertEqual(self.target.read_bytes(), contents)
        self.target.rename(self.target.with_suffix(".selected"))
        self.target.write_bytes(contents)
        replacement = admit_project_database(self.root)
        self.assertEqual(replacement.branch, "existing")
        self.assertNotEqual(
            replacement.expected_file_identity, existing.expected_file_identity
        )
        self.assertEqual(existing.expected_file_identity, identity)

    def test_missing_nondirectory_or_symlinked_root_is_an_error(self):
        file = self.root / "file"
        file.touch()
        link = self.root / "link"
        link.symlink_to(self.root, target_is_directory=True)
        for root in (self.root / "missing", file, link, Path("relative")):
            with self.subTest(root=root), self.assertRaises(OSError):
                admit_project_database(root)

    def test_state_directory_refuses_file_and_symlinks(self):
        destination = self.root / "other"
        for make in (
            self.target.parent.touch,
            lambda: self.target.parent.symlink_to(
                destination, target_is_directory=True
            ),
        ):
            make()
            with self.assertRaises(OSError):
                admit_project_database(self.root)
            self.target.parent.unlink()
        destination.mkdir()
        self.target.parent.symlink_to(destination, target_is_directory=True)
        with self.assertRaises(OSError):
            admit_project_database(self.root)

    def test_target_refuses_directory_fifo_and_symlinks(self):
        self.target.parent.mkdir()
        self.target.mkdir()
        with self.assertRaises(OSError):
            admit_project_database(self.root)
        self.target.rmdir()
        destination = self.root / "other.duckdb"
        for make in (
            lambda: os.mkfifo(self.target),
            lambda: self.target.symlink_to(destination),
        ):
            make()
            with self.assertRaises(OSError):
                admit_project_database(self.root)
            self.target.unlink()
        destination.touch()
        self.target.symlink_to(destination)
        with self.assertRaises(OSError):
            admit_project_database(self.root)

    def test_lookup_errors_propagate_without_resolving_another_branch(self):
        self.target.parent.mkdir()
        with patch.object(
            file_adapter__shared.os,
            "stat",
            side_effect=PermissionError(errno.EACCES, "fixture refusal"),
        ) as lookup:
            with self.assertRaises(PermissionError):
                admit_project_database(self.root)
            lookup.assert_called_once()
