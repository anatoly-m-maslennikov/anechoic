"""The native grant/schema case fails closed on stale evidence or DDL."""

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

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
            ["AN-S-5308@10", "AN-S-5330@4", "AN-S-5354@4"],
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
            (cases._RUNTIME_SPEC, 10, 9, "AN-S-5308@10"),
            (cases._ENDPOINT_SPEC, 4, 2, "AN-S-5330@4"),
            (cases._SCHEMA_SPEC, 4, 3, "AN-S-5354@4"),
            (self.ddl("AN-S-5855@2")["path"], 2, 1, "AN-S-5855@2"),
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
            "its own setup, rather than Runtime",
            "runtime-wide setup, with Runtime",
        )
        with self.assertRaisesRegex(
            ValueError, "Each owner runs its own setup"
        ):
            cases.generate(self.root)

    def test_wrong_checked_table_roster_refuses_generation(self):
        self.change(
            cases._TABLE_CONTRACT,
            '"canon.mrt_resolved_templates"',
            '"canon.mrt_project"',
        )
        with self.assertRaisesRegex(ValueError, "Lean fixed table roster"):
            cases.generate(self.root)

    def test_wrong_ddl_identity_refuses_generation(self):
        self.change(self.ddl("AN-S-5855@2")["path"], '⟨"C211",', '⟨"C217",')
        with self.assertRaisesRegex(ValueError, "Invalid DDL identity"):
            cases.generate(self.root)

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
        source = self.ddl("AN-S-5855@2")
        relative = Path(source["path"]).relative_to(cases._STUDIO_ATOMS)
        wrong_file = alternate_atoms / relative
        wrong_file.parent.mkdir(parents=True)
        wrong_file.write_bytes((self.atoms / relative).read_bytes() + b"\n")
        for row in self.case["authorities"]:
            if row.get("owner") == "C211" and row != source:
                sibling = Path(row["path"]).relative_to(cases._STUDIO_ATOMS)
                (alternate_atoms / sibling).write_bytes(
                    (self.atoms / sibling).read_bytes()
                )
        with (
            mock.patch.object(native.Path, "cwd", return_value=self.root),
            mock.patch.object(native._c202_process, "launch") as launch,
            self.assertRaisesRegex(
                ValueError, "does not match Active AN-S-5855@2"
            ),
        ):
            native.check(
                self.root / "unused-binary", alternate_atoms, self.artifact
            )
        launch.assert_not_called()

    def ddl(self, pin):
        return next(
            row for row in self.case["authorities"] if row.get("pin") == pin
        )
