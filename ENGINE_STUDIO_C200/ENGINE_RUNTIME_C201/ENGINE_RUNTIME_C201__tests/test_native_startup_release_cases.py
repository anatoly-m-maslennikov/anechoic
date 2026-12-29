"""The native grant/schema case fails closed on stale evidence or DDL."""

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from ..linux_canon.prepare_container_canon__shared import stage_schema
from . import native_startup_grants as native
from . import startup_release_cases as cases


class NativeStartupReleaseCaseTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.root = Path(directory).resolve()
        project = Path(__file__).resolve().parents[3]
        self.case = cases.generate(project)["cases"][0]
        paths = {row["path"] for row in self.case["authorities"]}
        for row in self.case["bindings"]:
            paths.update(
                (
                    row["binding_path"],
                    row["source_path"],
                    row["active_authority"]["path"],
                )
            )
        for path in paths:
            destination = self.root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            copyfile(project / path, destination)
        self.atoms = self.root / cases._STUDIO_ATOMS
        self.artifact = self.root / "native-cases.json"
        cases.write_generated_case(self.root, self.artifact)

    def change(self, relative, old, new):
        path = self.root / relative
        content = path.read_text(encoding="utf-8")
        self.assertIn(old, content)
        path.write_text(content.replace(old, new, 1), encoding="utf-8")

    def test_closed_case_pins_live_fixed_catalogs_and_native_provision(self):
        case = native._generated_case(self.root, self.artifact)
        self.assertEqual(case, self.case)
        self.assertEqual(case["case_id"], "c201-issued-native-startup-grants")
        self.assertEqual(case["owner_roster"], ["C211", "C217", "C213"])
        self.assertEqual(
            [
                row["pin"]
                for row in case["authorities"]
                if "pin" in row and "owner" not in row
            ],
            ["AN-S-5308@12", "AN-S-5330@6", "AN-S-5354@5"],
        )
        self.assertEqual(
            {
                (row["owner"], row["table"], row["pin"])
                for row in case["authorities"]
                if "owner" in row
            },
            {
                ("C211", "anechoic_loader.stg_atoms", "AN-S-5853@1"),
                (
                    "C211",
                    "anechoic_loader.stg_ops_ingestion_issues_atoms",
                    "AN-S-5865@1",
                ),
                (
                    "C211",
                    "anechoic_loader.stg_ops_load_attempts",
                    "AN-S-5855@2",
                ),
                ("C217", "atom_processor.int_parsed_atoms", "AN-S-5880@1"),
                (
                    "C217",
                    "atom_processor.int_parsed_atom_relations",
                    "AN-S-5881@1",
                ),
                (
                    "C217",
                    "atom_processor.ops_parse_atom_issues",
                    "AN-S-5882@1",
                ),
                (
                    "C217",
                    "atom_processor.ops_startup_reprojection",
                    "AN-S-5931@1",
                ),
                ("C213", "canon.mrt_model", "AN-S-5884@1"),
                ("C213", "canon.mrt_resolved_templates", "AN-S-5885@1"),
            },
        )
        self.assertEqual(len(case["bindings"]), 9)
        self.assertIn(
            ("EP1", "AN-S-5339@2"),
            [(row["endpoint_id"], row["pin"]) for row in case["bindings"]],
        )
        self.assertIn(
            ("EP5", "AN-S-5346@2"),
            [(row["endpoint_id"], row["pin"]) for row in case["bindings"]],
        )

    def test_stale_active_refs_refuse_generation(self):
        for relative, expected, old, pin in (
            (cases._RUNTIME_SPEC, 12, 11, "AN-S-5308@12"),
            (cases._ENDPOINT_SPEC, 6, 5, "AN-S-5330@6"),
            (cases._SCHEMA_SPEC, 5, 4, "AN-S-5354@5"),
            (self.ddl("AN-S-5855@2")["path"], 2, 1, "AN-S-5855@2"),
            (self.ddl("AN-S-5931@1")["path"], 1, 2, "AN-S-5931@1"),
        ):
            with self.subTest(pin=pin):
                path = self.root / relative
                original = path.read_bytes()
                try:
                    self.change(
                        relative, f"version: {expected}\n", f"version: {old}\n"
                    )
                    with self.assertRaisesRegex(ValueError, pin):
                        cases.generate(self.root)
                finally:
                    path.write_bytes(original)

    def test_missing_runtime_fresh_owner_clause_refuses_generation(self):
        self.change(
            cases._RUNTIME_SPEC,
            "Setup does\nnot transfer writer authority.",
            "Setup may transfer writer authority.",
        )
        with self.assertRaisesRegex(
            ValueError, "not transfer writer authority"
        ):
            cases.generate(self.root)

    def test_missing_schema_retained_verification_clause_refuses_generation(
        self,
    ):
        self.change(
            cases._SCHEMA_SPEC,
            "never\ncreates, repairs or migrates it",
            "may\ncreate, repair or migrate it",
        )
        with self.assertRaisesRegex(ValueError, "Retained startup checks"):
            cases.generate(self.root)

    def test_wrong_checked_table_roster_refuses_generation(self):
        path = self.root / cases._TABLE_CONTRACT
        original = path.read_bytes()
        for old, new in (
            ('"canon.mrt_resolved_templates"', '"canon.mrt_project"'),
            (', "atom_processor.ops_startup_reprojection"', ""),
        ):
            with self.subTest(table=old):
                try:
                    self.change(cases._TABLE_CONTRACT, old, new)
                    with self.assertRaisesRegex(
                        ValueError, "Lean fixed table roster"
                    ):
                        cases.generate(self.root)
                finally:
                    path.write_bytes(original)

    def test_wrong_ddl_identity_refuses_generation(self):
        self.change(self.ddl("AN-S-5855@2")["path"], '⟨"C211",', '⟨"C217",')
        with self.assertRaisesRegex(ValueError, "Invalid DDL identity"):
            cases.generate(self.root)

    def test_only_completion_carrier_uses_plain_create_table(self):
        for pin, old, new in (
            ("AN-S-5882@1", "CREATE TABLE IF NOT EXISTS ", "CREATE TABLE "),
            ("AN-S-5931@1", "CREATE TABLE ", "CREATE TABLE IF NOT EXISTS "),
        ):
            with self.subTest(pin=pin):
                relative = self.ddl(pin)["path"]
                path = self.root / relative
                original = path.read_bytes()
                try:
                    self.change(relative, old, new)
                    with self.assertRaisesRegex(ValueError, "declared CREATE"):
                        cases.generate(self.root)
                finally:
                    path.write_bytes(original)

    def test_canon_staging_ships_the_exact_completion_carrier(self):
        active_atoms = (
            Path(__file__).resolve().parents[3] / cases._STUDIO_ATOMS
        )
        staged = self.root / "packaged-atoms"
        stage_schema(active_atoms, staged)
        source = self.ddl("AN-S-5931@1")
        relative = Path(source["path"]).relative_to(cases._STUDIO_ATOMS)
        self.assertEqual(
            (staged / relative).read_bytes(),
            (active_atoms / relative).read_bytes(),
        )
        native._catalog(staged, "C217", self.case["authorities"])

    def test_provision_binding_ref_is_not_a_prefix_match(self):
        binding = next(
            row
            for row in self.case["bindings"]
            if row["endpoint"] == "provision_database"
        )
        self.change(binding["binding_path"], "AN-S-5346@2", "AN-S-5346@20")
        with self.assertRaisesRegex(
            ValueError, "exact checked binding AN-S-5346@2"
        ):
            cases.generate(self.root)

    def test_artifact_refuses_drift_even_at_same_active_revision(self):
        path = self.root / cases._RUNTIME_SPEC
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "case artifact is stale"):
            native._generated_case(self.root, self.artifact)

    def test_mismatched_atoms_input_refuses_before_c202_launch(self):
        alternate_atoms = self.root / "alternate-atoms"
        for row in self.case["authorities"]:
            if "owner" in row:
                relative = Path(row["path"]).relative_to(cases._STUDIO_ATOMS)
                target = alternate_atoms / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(self.atoms / relative, target)
        for pin in ("AN-S-5855@2", "AN-S-5931@1"):
            with self.subTest(pin=pin):
                relative = Path(self.ddl(pin)["path"]).relative_to(
                    cases._STUDIO_ATOMS
                )
                wrong_file = alternate_atoms / relative
                original = wrong_file.read_bytes()
                try:
                    wrong_file.write_bytes(original + b"\n")
                    with (
                        mock.patch.object(
                            native.Path, "cwd", return_value=self.root
                        ),
                        mock.patch.object(
                            native._c202_process, "launch"
                        ) as launch,
                        self.assertRaisesRegex(
                            ValueError, f"does not match Active {pin}"
                        ),
                    ):
                        native.check(
                            self.root / "unused-binary",
                            alternate_atoms,
                            self.artifact,
                        )
                    launch.assert_not_called()
                finally:
                    wrong_file.write_bytes(original)

    def ddl(self, pin):
        return next(
            row for row in self.case["authorities"] if row.get("pin") == pin
        )
