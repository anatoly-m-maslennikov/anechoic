"""Native reflection controls for the fixed, fresh-only C217 table."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import duckdb

from ..declarations import owner_catalog
from ..schema_setup__shared import verify_retained_schema

_ATOMS = (
    Path(__file__).resolve().parents[4]
    / "_anechoic_anechoic/ENGINE_STUDIO_C200"
)
_TABLE = "atom_processor.ops_startup_reprojection"


class StartupReprojectionCatalogTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = owner_catalog(_ATOMS, "C217")
        (cls.completion,) = tuple(
            row for row in cls.catalog.declarations if row.name == _TABLE
        )

    def test_catalog_admission_requires_the_exact_completion_declaration(self):
        self.assertEqual(self.completion.atom_revision, "AN-S-5931@1")
        for substitute in (
            (),
            (replace(self.completion, owner="C211"),),
            (replace(self.completion, atom_revision="AN-S-5931@2"),),
            (
                replace(
                    self.completion,
                    sql="CREATE VIEW atom_processor.ops_startup_reprojection AS SELECT 1",
                ),
            ),
        ):
            with self.subTest(substitute=substitute):
                altered = replace(
                    self.catalog,
                    declarations=tuple(
                        row
                        for row in self.catalog.declarations
                        if row != self.completion
                    )
                    + substitute,
                )
                with self.assertRaises(ValueError):
                    altered.verify(altered.basis)

    def test_retained_verification_is_read_only_and_checks_native_definition(
        self,
    ):
        for label, mutate in (
            ("exact", ()),
            (
                "missing",
                ("DROP TABLE atom_processor.ops_startup_reprojection",),
            ),
            (
                "foreign definition",
                (
                    "ALTER TABLE atom_processor.ops_startup_reprojection ADD COLUMN extra INTEGER",
                ),
            ),
            (
                "wrong kind",
                (
                    "DROP TABLE atom_processor.ops_startup_reprojection",
                    "CREATE VIEW atom_processor.ops_startup_reprojection AS SELECT 1",
                ),
            ),
        ):
            with self.subTest(label=label), TemporaryDirectory() as directory:
                database = Path(directory) / "project.duckdb"
                with duckdb.connect(database) as writer:
                    for sql, parameters in self.catalog.statements():
                        writer.execute(sql, parameters)
                    self.assertEqual(
                        writer.execute(
                            "SELECT count(*) FROM atom_processor.ops_startup_reprojection"
                        ).fetchall(),
                        [(0,)],
                    )
                    for sql in mutate:
                        writer.execute(sql)
                original = database.read_bytes()
                with duckdb.connect(database, read_only=True) as reader:

                    def read(_invocation, sql, parameters):
                        return {
                            "data": {
                                "rows": reader.execute(
                                    sql, parameters
                                ).fetchall()
                            }
                        }

                    args = (self.catalog, self.catalog.basis, read, "retained")
                    if mutate:
                        with self.assertRaisesRegex(
                            ValueError,
                            f"Retained C217 schema differs: {_TABLE}",
                        ):
                            verify_retained_schema(*args)
                    else:
                        verify_retained_schema(*args)
                self.assertEqual(database.read_bytes(), original)
