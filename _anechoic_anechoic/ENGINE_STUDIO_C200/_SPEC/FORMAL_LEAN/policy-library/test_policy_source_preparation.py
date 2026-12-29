"""Check that source-only and typed verification share the baseline artifacts."""

import json
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import verify


class PolicySourcePreparation(unittest.TestCase):
    def test_cli_materializes_the_same_exact_sources_without_elaboration(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            active = root / "active"
            ready = root / "ready"
            review = root / "pinned-ready"
            ready_typed = root / "ready-typed"
            pinned = review / "selected.md"
            baseline = {"Policies/sample": "import Lean\n", "Selected": "def active := 1\n"}
            replacement = {**baseline, "Selected": "def ready := 2\n"}

            def sources(_lean):
                return {None: baseline, review: replacement}[verify.READY_REVIEW]

            with (
                patch.object(verify, "READY_REVIEW", None),
                patch.object(verify, "check_review") as check_review,
                patch.object(verify, "component_identity_checks", return_value="identity\n"),
                patch.object(verify, "registered_components", return_value=[({}, pinned)]),
                patch.object(verify, "compile_sources", side_effect=sources),
                patch.object(verify, "authored_endpoint_checks", return_value=("endpoints\n", "marked\n")),
                patch.object(verify, "active_endpoint_sources", return_value="selected\n"),
                patch.object(verify, "elaborate_case", return_value=(None, "")) as elaborate,
            ):
                self._main(active, "--sources-only")
                check_review.assert_not_called()
                self._main(ready, "--sources-only", "--ready-review-dir", str(review))
                check_review.assert_called_once_with(review)
                elaborate.assert_not_called()
                self._main(ready_typed, "--ready-review-dir", str(review))
                elaborate.assert_called_once_with(Path("lean").resolve(), ready_typed / "runs/baseline", replacement)

            active_files, ready_files = map(self._files, (active, ready))
            self.assertEqual(ready_files, self._files(ready_typed))
            selected = "runs/baseline/Selected.lean"
            self.assertEqual(active_files.pop(selected), b"def active := 1\n")
            self.assertEqual(ready_files.pop(selected), b"def ready := 2\n")
            self.assertEqual(active_files, ready_files)
            self.assertEqual(ready_files, {
                "ActiveEndpointSources.lean": b"selected\n",
                "authored_endpoints.lean": b"endpoints\n",
                "component_contract_paths.txt": f"{pinned}\n".encode(),
                "component_identities.lean": b"identity\n",
                "marked_endpoint_paths.txt": b"marked\n",
                "runs/baseline/Policies/sample.lean": b"import Lean\n",
            })

    def test_active_endpoint_emitter_keeps_provenance_and_selects_admitted_keys(self):
        with patch.object(verify, "authored_endpoint_records", return_value=("  retainedRow", [])) as records:
            source = verify.active_endpoint_sources()
        records.assert_called_once_with(active_only=True)
        self.assertIn("def authoredActiveEndpointSources : List AuthoredEndpointManifest := [\n  retainedRow]", source)
        self.assertIn("authoredActiveEndpointSources.filter (fun source => isAdmittedEndpointKey source.entry.key)", source)
        self.assertIn("selectedEndpoints (activeEndpointSources.map (·.entry.key))", source)
        self.assertIn("match activeEndpointSources.filter", source)

    def test_ep25_uses_the_exact_registered_active_solution(self):
        entry, = (row for row in json.loads(verify.REGISTRATION.read_text())["entries"]
                  if row["owner_id"] == "C213" and row["name"] == "build_model")
        atom = verify.STUDIO.parents[1] / entry["path"]
        path, atom_id, version, digest = verify.active_carrier_provenance(atom, verify.STUDIO)
        emitted = verify.active_ep25_source()
        for section in ("Access", "Contract", "Solution"):
            self.assertEqual(emitted.count(verify.lean_section(atom, f"Formal {section}")), 1)
        self.assertIn(f"{path}#{atom_id}@{version}:{digest}", emitted)
        self.assertNotIn("import project.anechoic_structure", emitted)
        with TemporaryDirectory() as directory:
            registration = Path(directory) / "registration.json"
            registration.write_text(json.dumps({"entries": [{**entry, "ref": f"{atom_id}@1"}]}))
            with (patch.object(verify, "REGISTRATION", registration),
                  self.assertRaisesRegex(ValueError, "expected registered Active EP25")):
                verify.active_ep25_source()

    def _main(self, destination, *flags):
        with patch.object(sys, "argv", ["verify.py", "lean", "--report-dir", str(destination), *flags]):
            verify.main()

    def _files(self, root):
        return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


class ImportManifestSources(unittest.TestCase):
    def test_active_duckdb_declaration_preserves_access_exports_and_coverage(self):
        with patch.dict("os.environ", {"ANECHOIC_STUDIO_INCLUDE_DRAFTS": "0"}):
            atom, = (path for path in verify.studio_atoms() if path.name.startswith("AN-S-5874-"))
            self.assertEqual(verify.status(atom), "active")
            self.assertEqual(verify.active_carrier_provenance(atom, verify.STUDIO)[2], "2")
            manifests = verify.main_import_manifest_sources()
            coverage = verify.library_import_checks(verify.library_import_sources())

        source = manifests["duckdb"]
        self.assertEqual(source, "\n".join(verify.lean_section(atom, f"Formal {heading}")
                                           for heading in ("Identity", "Access", "Contract", "Solution")))
        self.assertIn('registry := .cratesIo\n  package := "libduckdb-sys"\n  moduleName := "libduckdb_sys"', source)
        self.assertEqual(verify.lean_section(atom, "Formal Access"),
                         "namespace MainImports.duckdb\n\ndef access : Api.Access where\n"
                         "  imports := [.module identity.moduleName]\n\nend MainImports.duckdb\n")
        self.assertEqual(re.findall(r'"(duckdb_[^"]+)"', source), [
            "duckdb_open_ext", "duckdb_connect", "duckdb_extract_statements",
            "duckdb_prepare_extracted_statement", "duckdb_execute_prepared",
            "duckdb_execute_prepared_streaming", "duckdb_fetch_chunk", "duckdb_disconnect", "duckdb_close",
        ])
        checks = verify.main_import_manifest_checks(manifests)
        self.assertIn("MainImports.duckdb.manifest", checks)
        self.assertIn("#guard FormalSpec.import_manifests_valid mainImportManifests", checks)
        self.assertIn("check_import_manifest_coverage `EndpointImports_create_database ``mainImportManifests", coverage)

    def test_layouts_are_additive_and_archived_manifest_is_not_a_fallback(self):
        studio = self._fixture_studio()
        current = studio / "AN-S-1-SWE-IMPORT_DECLARATION--selected.md"
        legacy = studio / "AN-S-2-SWE-IMPORT_MANIFEST--legacy.md"
        archived = studio / "09_archived/AN-S-1@1-SWE-IMPORT_MANIFEST--selected.md"
        self._carrier(current, "selected", access="selected")
        self._carrier(legacy, "legacy")
        archived.parent.mkdir()
        self._carrier(archived, "selected", status="archived")

        verify.validate_atom_layouts()
        manifests = verify.main_import_manifest_sources()
        self.assertEqual(set(manifests), {"selected", "legacy"})
        self.assertIn("def access", manifests["selected"])
        self.assertNotIn("def access", manifests["legacy"])
        current.unlink()
        self.assertEqual(set(verify.main_import_manifest_sources()), {"legacy"})

    def test_layout_and_namespace_checks_reject_malformed_or_duplicate_imports(self):
        studio = self._fixture_studio()
        current = studio / "AN-S-1-SWE-IMPORT_DECLARATION--selected.md"
        legacy = studio / "AN-S-2-SWE-IMPORT_MANIFEST--legacy.md"
        self._carrier(current, "selected")
        with self.assertRaisesRegex(ValueError, "Formal Identity, Formal Access, Formal Contract"):
            verify.validate_atom_layouts()
        self._carrier(current, "selected", access="wrong")
        with self.assertRaisesRegex(ValueError, "one common Import Manifest namespace"):
            verify.main_import_manifest_sources()
        self._carrier(current, "selected", access="selected")
        self._carrier(legacy, "selected")
        with self.assertRaisesRegex(ValueError, "duplicate Import Manifest namespace selected"):
            verify.main_import_manifest_sources()
        self._carrier(legacy, "legacy", access="legacy")
        with self.assertRaisesRegex(ValueError, "Formal Identity, Formal Contract, Formal Solution"):
            verify.validate_atom_layouts()

    def _fixture_studio(self):
        studio = Path(self.enterContext(TemporaryDirectory())).resolve()
        root = studio / "_SPEC/FORMAL_LEAN/policy-library"
        root.mkdir(parents=True)
        self.enterContext(patch.object(verify, "ROOT", root))
        self.enterContext(patch.dict("os.environ", {"ANECHOIC_STUDIO_INCLUDE_DRAFTS": "0"}))
        self.enterContext(patch.object(verify, "studio_atoms", side_effect=lambda: verify.active_or_draft_atoms(studio)))
        return studio

    def _carrier(self, path, namespace, *, access=None, status="active"):
        sections = [("Identity", namespace, "identity"), ("Contract", namespace, "manifest"),
                    ("Solution", namespace, "solution")]
        if access is not None:
            sections.insert(1, ("Access", access, "access"))
        path.write_text(f"---\nstate:\n  status: {status}\n---\n\n## Summary\n\nImport\n\n## Purpose\n\nBind symbols.\n"
                        + "".join(f"\n## Formal {heading}\n\n```lean\nnamespace MainImports.{slug}\n"
                                  f"def {name} := ()\nend MainImports.{slug}\n```\n"
                                  for heading, slug, name in sections))


if __name__ == "__main__":
    unittest.main()
