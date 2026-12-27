"""Verify a disposable fixed Project DB via pinned C202, with only RO grants."""

import argparse
import json
from functools import partial
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

import duckdb

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import C209Adapter
from ...LIBRARIES.schema_setup.declarations import owner_catalog, reflect_views
from ...LIBRARIES.schema_setup.schema_setup__shared import Declaration
from ...PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
)
from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
)
from .._c202_process import SharedC202
from .._live_admission import _AdapterCredential
from .._project_database_intake import admit_project_database
from .._retained_database_basis import RetainedOwner, verify_retained_basis
from ..startup_grants import _Issuer, _new_config


class NativeRetainedBasis(TestCase):
    def __init__(self, binary, atoms, verified):
        super().__init__()
        self.binary = binary
        self.atoms = atoms
        self.verified = verified

    def seed(self, path, catalogs, mutation):
        # Fixture creation/mutation is finished and closed before native reopen.
        with duckdb.connect(str(path)) as database:
            for owner in catalogs.values():
                for sql, parameters in owner.statements():
                    database.execute(sql, parameters)
            database.execute(
                "INSERT INTO canon.mrt_model VALUES (?, ?::JSON)",
                [self.verified.basis, json.dumps(self.verified.document)],
            )
            database.executemany(
                "INSERT INTO canon.mrt_resolved_templates VALUES (?, ?, ?::JSON)",
                [
                    (row["id"], self.verified.basis, json.dumps(row))
                    for row in self.verified.document["templates"]
                ],
            )
            if mutation:
                database.execute(mutation)

    def model_catalog(self, views):
        catalog = owner_catalog(self.atoms, "C213", regular_canon=views)
        if not views:
            return catalog
        # The exact view declarations are Draft, so only this control opts into them.
        drafts = self.atoms / "PROCESSORS_C204/PROJECT_MODEL_C213/01_draft"
        declarations = []
        for rev, name in (
            ("AN-S-5919@1", "canon.v_resolved_template_identities"),
            ("AN-S-5920@1", "canon.v_resolved_template_sections"),
            ("AN-S-5921@1", "canon.v_resolved_relation_catalog"),
        ):
            (path,) = drafts.glob(f"{rev}-draft-SWE-VIEW_DDL--*.md")
            ddl = path.read_text(encoding="utf-8").split("## Formal DDL", 1)[1]
            sql = ddl.split("```sql\n", 1)[1].split("```", 1)[0].strip()
            declarations.append(Declaration(rev, "C213", name, sql, ""))
        return reflect_views(self.atoms, catalog, declarations)

    def check(self, *, views=False, mutation=None, failure=None):
        catalogs = {
            "loader": owner_catalog(self.atoms, "C211"),
            "projection": owner_catalog(self.atoms, "C217"),
            "model": self.model_catalog(views),
        }
        with TemporaryDirectory(prefix="retained-", dir="/tmp") as scratch:
            root = Path(scratch).resolve()
            project = root / "project"
            state = project / ".anechoic_runtime"
            state.mkdir(parents=True)
            self.seed(state / "project.duckdb", catalogs, mutation)
            intake = admit_project_database(project)
            self.assertEqual(intake.branch, "existing")
            with intake.target.open("rb") as stream:
                before = file_digest(stream, "sha256").digest()

            config = _new_config()
            scope = Scope("retained-test", "native-test", str(uuid4()))
            # These are fixture grants, not additions to packaged admission.
            issuer = _Issuer.for_existing(intake, scope, config)
            owners = {
                name: RetainedOwner(
                    catalog,
                    catalog.basis,
                    issuer.owner(catalog.owner, "RO", (("read_sql", False),)),
                )
                for name, catalog in catalogs.items()
            }
            socket = root / "db.sock"
            grants = root / "grants.json"
            grants.touch(mode=0o600)
            grants.write_text(json.dumps(config), encoding="utf-8")
            instance = config["server_instance"]
            adapter_for = partial(
                C209Adapter,
                socket,
                credential=_AdapterCredential(
                    socket,
                    scope.instance_id,
                    "C209",
                    issuer.bearer,
                    ("open_database", "execute_query"),
                ),
                server_instance=instance,
            )
            with SharedC202(self.binary, socket, grants, instance).running():
                verify = partial(
                    verify_retained_basis,
                    adapter_for,
                    "retained-test",
                    self.verified,
                    **owners,
                )
                if failure:
                    with self.assertRaisesRegex(ValueError, failure):
                        verify()
                else:
                    verify()
            with intake.target.open("rb") as stream:
                self.assertEqual(
                    file_digest(stream, "sha256").digest(), before
                )
            self.assertEqual(list(state.iterdir()), [intake.target])

    def runTest(self):
        self.check()
        self.check(views=True)
        self.check(
            mutation="ALTER TABLE atom_processor.int_parsed_atoms ADD COLUMN mismatch INTEGER",
            failure=r"Retained C217 schema differs: atom_processor\.int_parsed_atoms",
        )
        self.check(
            views=True,
            mutation="DROP VIEW canon.v_resolved_relation_catalog",
            failure=r"Retained C213 schema differs: canon\.v_resolved_relation_catalog",
        )
        self.check(
            mutation="UPDATE canon.mrt_model SET model = '{}'::JSON",
            failure="Committed Model does not match",
        )
        self.check(
            mutation="UPDATE canon.mrt_resolved_templates SET basis = 'mismatch'",
            failure="Committed Templates do not match",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "atoms", "model", "package", "lean"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    # Verification consumes the same startup receipt; no C217/formal work is dispatched.
    image = ImageBasis(
        args.model, args.package, args.lean, args.package, args.package
    )
    test = NativeRetainedBasis(
        args.binary.resolve(strict=True), args.atoms, image.verify()
    )
    test.debug()
    print(
        "PASS native retained basis: exact tables/views, schema/Model/Template refusal, unchanged DB"
    )


if __name__ == "__main__":
    main()
