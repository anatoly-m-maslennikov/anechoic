"""Focused review controls. Set STUDIO_REVIEW_TEST_LEAN to run the real Lean fixture."""

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_source_plan as source_plan
import review_active_formal as review

sys.path.insert(0, str(review.REPO))
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (  # noqa: E402
    record_model_build,
)


class ReviewFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve()
        self.repo = self.directory / "repo"
        self.endpoints = self.repo / review.ROOT.relative_to(review.REPO)
        self.endpoints.mkdir(parents=True)
        self.exporter = self.endpoints / review.EXPORTER
        shutil.copyfile(review.ROOT / review.EXPORTER, self.exporter)
        self.case_ids = self.exporter_case_ids()
        self.write(self.endpoints / "SHA256SUMS", f"{review.file_digest(self.exporter)}  {review.EXPORTER}\n")
        self.emission = self.directory / "emitter"
        self.policy = self.emission / "contract-check/runs/baseline"
        self.policy.mkdir(parents=True)
        self.out = self.directory / "plan"
        self.pins = self.directory / "pins.json"
        self.payload, self.inventory = self.make_case_payload()
        self.pins.write_text(json.dumps(self.inventory), encoding="utf-8")
        self.package = self.directory / "c213-package"
        self.package.mkdir()
        self.model = self.directory / "model.json"
        self.write(self.model, "{}\n")
        self.c213_source = self.directory / "C213.lean"
        self.write(self.c213_source, "def canonFixture := 4\n")
        self.c213_receipt = self.package / review.C213_SOURCE_PINS
        self.write(self.c213_receipt, json.dumps({"schema": "c213-canonical-source-pins/v1",
            "compiler_sources": {"C213.lean": review.file_digest(self.c213_source)}}))
        self.driver = self.endpoints / "StatementLimit.lean"
        self.write(self.driver, "def main (_ : List String) : IO Unit := pure ()\n")
        self.plan_path = self.out / "plan.json"
        self.receipt_path = self.out / source_plan.PARSER_RECEIPT

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def exporter_case_ids(self):
        # Use the unchanged exporter as the case roster authority, not a second literal list.
        text = self.exporter.read_text(encoding="utf-8")
        expected = re.search(r"(?ms)^expected_ids = (\[.*?^\])", text)
        if expected is None:
            self.fail("unchanged exporter no longer declares the named test roster")
        return ast.literal_eval(expected[1])

    def make_case_payload(self):
        studio = self.repo / review.STUDIO
        inventory, pins = {}, {}
        for i, (role, component, endpoint) in enumerate(
            (("mcp", "C207", "mcp_call_tool"), ("backend", "C206", "invoke_tool"),
             ("provider", "C221", "fixture")), 1
        ):
            atom = f"AN-S-{i}"
            path = studio / f"{atom}-fixture.md"
            self.write(path, f"---\natom_id: {atom}\nstate: {{status: active, version: 1}}\n---\nFixture\n")
            pin = {"path": path.name, "atom_id": atom, "revision": "1", "component": component,
                   "endpoint": endpoint, "sha256": review.file_digest(path)}
            inventory[path.relative_to(self.repo).as_posix()] = pin["sha256"]
            pins[role] = pin
        cases = [{"case_id": case_id, "action": "fixture", "input_variant": "fixture", "authoring_mode": "none",
                  "endpoint_binding": {"mcp_component": "C207", "mcp_method": "tools/call", "backend_component": "C206",
                                       "backend_endpoint": "invoke_tool", "provider_component": "C221",
                                       "provider_endpoint": "fixture", "public_tool": "fixture"},
                  "carrier_provenance": pins, "prior_receipts": [], "argument_fields": [],
                  "input_shape": {"required": [], "optional": []}} for case_id in self.case_ids]
        return {"schema": "stage1-mcp-effect-cases/v1", "cases": cases,
                "checked_sources": [f"{name}.olean" for name in review.EXPORT_INPUTS]}, inventory

    def emit(self, *, lean=None, bad_proof=False, flip_cases=False):
        with patch.object(source_plan, "carrier_capture", return_value=self.inventory), patch.object(
            source_plan, "c213_boundary", return_value=({"C213"}, review.file_digest(self.c213_receipt))
        ):
            source_plan.begin(self.repo, self.emission, self.out, self.pins)
            self.producer("Shared", "def shared := 1\n", policy=True)
            self.producer("PolicyProbe", "import Shared\n#guard shared == 1\ndef policyOk := true\n", policy=True)
            self.producer("Shared", "import C213\ndef shared := canonFixture + 1\n")
            self.producer("ReviewRoot", "import Shared\ndef rootChecked := shared\n")
            self.producer("DependentChecks", "import ReviewRoot\n#guard rootChecked == 5\n")
            proof = self.endpoints / "RootProof.lean"
            self.write(proof, f"import ReviewRoot\n#guard rootChecked == {0 if bad_proof else 5}\n")
            self.event("verifier", proof)
            fresh = self.endpoints / "Unrelated.lean"
            self.write(fresh, "#guard false\n")
            self.event("verifier", fresh)
            self.producer("ActiveEndpointSources", "import PolicyProbe\ndef endpointFixture := policyOk\n")
            self.producer(review.COVERAGE, "import ActiveEndpointSources\n#guard endpointFixture\n"
                          "def main : IO Unit := IO.println \"fixture formal coverage\"\n")
            payload = dict(self.payload)
            if flip_cases:
                payload["cases"] = list(reversed(self.payload["cases"]))
            serialized = json.dumps(json.dumps(payload, ensure_ascii=True), ensure_ascii=True)
            self.producer("ReleaseEffectTrace", "import ReleaseToolCoverage\n"
                          "namespace Anechoic.Programmatic.Endpoint.Stage1.ReleaseEffectTrace\n"
                          f"def main : IO Unit := IO.println {serialized}\nend Anechoic.Programmatic.Endpoint.Stage1.ReleaseEffectTrace\n")
            self.event("exporter", self.exporter, self.emission / "stage1_mcp_effect_cases.json")
            # The fixture tests review plumbing, not production StatementLimit semantics.
            args = (f"--root={self.endpoints}", "--run", str(self.driver), str(proof))
            self.event("parser-cap", *args)
            self.assertEqual(0, source_plan.finish(self.repo, self.emission, self.out, self.pins))
            if lean:
                with patch("os.getcwd", return_value=str(self.endpoints)):
                    self.assertEqual(0, source_plan.review_parser(self.repo, self.emission, self.plan_path, lean, *args))
        return review.load_plan(self.plan_path, self.repo)

    def event(self, phase, *args):
        if phase == "policy":
            work, search = self.policy, self.policy
        else:
            work, search = self.endpoints, f"{self.emission}:{self.policy}"
        source_plan.append_event(self.emission, work, search, phase, *args)

    def producer(self, name, text, *, policy=False):
        path = (self.policy if policy else self.endpoints) / f"{name}.lean"
        self.write(path, text)
        self.event("policy" if policy else "verifier", "-o",
                   (self.policy if policy else self.emission) / f"{name}.olean", path)

    def mutate_plan(self, callback):
        plan = json.loads(self.plan_path.read_text(encoding="utf-8"))
        callback(plan)
        self.write(self.plan_path, json.dumps(plan))

    def test_declared_indices_choose_both_policy_and_verifier_producers(self):
        plan = self.emit()
        selected = review.select(plan, ["ReviewRoot"])
        self.assertEqual([0, 1, 2, 3, 4, 5, 7, 8, 9], [job.index for job in selected])
        self.assertEqual((0,), selected[1].imports)
        self.assertEqual((2,), selected[3].imports)
        self.assertEqual([review.POLICY_ROOT, review.VERIFIER_ROOT],
                         [job.output_root for job in selected if job.module == "Shared"])
        self.assertIn(5, [job.index for job in review.select(plan, ["RootProof"])])
        self.assertIn(4, [job.index for job in review.select(plan, ["DependentChecks"])])
        for name in ("Gone", "C213", "PolicyProbe", "../ReviewRoot"):
            with self.subTest(name=name), self.assertRaisesRegex(review.ReviewError, "no local Active"):
                review.select(plan, [name])
        self.mutate_plan(lambda data: data["steps"][3]["imports"][0].update(producer=0))
        with self.assertRaisesRegex(review.ReviewError, "invalid declared resolution for Shared"):
            review.load_plan(self.plan_path, self.repo)

    def test_missing_producer_or_source_plan_error_is_not_overridden(self):
        self.emit()
        self.mutate_plan(lambda data: data["steps"][2].update(source=None))
        with self.assertRaisesRegex(review.ReviewError, "No emitted Lean source"):
            review.load_plan(self.plan_path, self.repo)
        self.mutate_plan(lambda data: data["findings"].append(
            {"level": "error", "code": "component-id-import", "endpoint_id": "EP28"}))
        with self.assertRaisesRegex(review.ReviewError, "blocking finding .*EP28"):
            review.load_plan(self.plan_path, self.repo)

    def test_stale_proof_and_exporter_bytes(self):
        plan = self.emit()
        proof = next(job for job in plan.jobs if job.source.stem == "RootProof")
        self.assertIsNotNone(proof.checkout_source)
        origin = self.endpoints / proof.source.name
        self.write(origin, "#guard false\n")
        with self.assertRaisesRegex(review.ReviewError, "Current checkout Lean source .*digest changed"):
            review.source_bytes(proof)
        self.write(proof.source, "#guard true\n")
        with self.assertRaisesRegex(review.ReviewError, "Planned Lean source .*digest changed"):
            review.source_bytes(proof)
        self.write(self.exporter, "#!/bin/sh\nexit 0\n")
        with self.assertRaisesRegex(review.ReviewError, "Named Stage 1 exporter digest changed"):
            review.pinned_bytes(self.exporter, plan.exporter_sha256, "Named Stage 1 exporter")

    def test_absent_or_mismatched_parser_receipt_refuses_before_any_lean(self):
        plan = self.emit()
        with patch.object(review, "run") as lean:
            with self.assertRaisesRegex(review.ReviewError, "Passing statement-cap receipt is not a direct file"):
                self.execute(plan, Path("/no/Lean-will-be-started"))
            self.write(self.receipt_path, json.dumps({"schema": source_plan.PARSER_SCHEMA, "plan_sha256": "0" * 64}))
            with self.assertRaisesRegex(review.ReviewError, "does not bind this source plan"):
                self.execute(plan, Path("/no/Lean-will-be-started"))
            lean.assert_not_called()

    def test_parser_receipt_plan_roster_and_driver_binding(self):
        plan = self.emit()
        chosen = review.select(plan, ["ReviewRoot"])
        with self.assertRaisesRegex(review.ReviewError, "Passing statement-cap receipt is not a direct file"):
            review.verify_parser_receipt(plan, self.repo, self.inventory, chosen)
        receipt = {"schema": source_plan.PARSER_SCHEMA, "plan_sha256": plan.sha256,
                   "carrier_pins_sha256": plan.carrier_sha256, "active_carriers": self.inventory, **plan.parser_cap}
        self.write(self.receipt_path, json.dumps(receipt | {"plan_sha256": "0" * 64}))
        with self.assertRaisesRegex(review.ReviewError, "does not bind this source plan"):
            review.verify_parser_receipt(plan, self.repo, self.inventory, chosen)
        self.write(self.receipt_path, json.dumps(receipt | {"inputs_sha256": "0" * 64}))
        with self.assertRaisesRegex(review.ReviewError, "digest differs from its ordered inputs"):
            review.verify_parser_receipt(plan, self.repo, self.inventory, chosen)
        self.write(self.receipt_path, json.dumps(receipt))
        self.assertEqual(1, review.verify_parser_receipt(plan, self.repo, self.inventory, chosen)["input_count"])
        self.write(self.driver, "-- different parser\n")
        with self.assertRaisesRegex(review.ReviewError, "Statement-cap driver digest changed"):
            review.verify_parser_receipt(plan, self.repo, self.inventory, chosen)

    def test_active_case_carriers_and_export_digest(self):
        artifact = self.directory / "effect-cases.json"
        self.write(artifact, json.dumps(self.payload))
        studio = self.repo / review.STUDIO
        self.assertEqual(review.file_digest(artifact), review.verify_cases(artifact, studio, self.inventory)["sha256"])
        with self.assertRaisesRegex(review.ReviewError, "not bound to the exact Static Active pin"):
            review.verify_cases(artifact, studio, {})
        self.write(studio / "AN-S-1-fixture.md", "changed Active carrier\n")
        with self.assertRaisesRegex(review.ReviewError, "carrier bytes differ"):
            review.verify_cases(artifact, studio, self.inventory)
        self.write(artifact, "{}")
        with self.assertRaisesRegex(review.ReviewError, "carrier/export verification failed"):
            review.verify_cases(artifact, studio, self.inventory)

    def prepare_lean(self):
        value = os.environ.get("STUDIO_REVIEW_TEST_LEAN")
        if not value:
            self.skipTest("set STUDIO_REVIEW_TEST_LEAN to the real pinned Lean 4.31.0 executable")
        lean = Path(value).resolve(strict=True)
        version = subprocess.check_output([lean, "--version"], text=True).strip()
        self.assertRegex(version, review.LEAN_PIN)
        # A compiled fixture Canon, never a replacement for the real C213 package.
        subprocess.run([lean, f"--root={self.directory}", review.WARNINGS, "-o", self.package / "C213.olean",
                        self.c213_source], cwd=self.directory, check=True)
        record_model_build(self.model, self.package, version)
        return lean

    def execute(self, plan, lean):
        scratch = Path(tempfile.mkdtemp(dir=self.directory, prefix="review-"))
        self.scratch = scratch
        with patch.object(source_plan, "carrier_capture", return_value=self.inventory):
            return review.review(plan, ["ReviewRoot"], scratch=scratch, lean=lean, repo=self.repo,
                                 package=self.package, model=self.model, exporter=self.exporter, timeout=30)

    def test_real_lean_compiles_fresh_scoped_proofs_and_runs_unchanged_exporter(self):
        lean = self.prepare_lean()
        plan = self.emit(lean=lean)
        result = self.execute(plan, lean)
        self.assertEqual(self.case_ids, result["stage1_effect_cases"]["case_ids"])
        self.assertEqual(self.inventory, {str(review.STUDIO / path): sha
            for path, sha in result["stage1_effect_cases"]["carriers"].items()})
        self.assertEqual(review.file_digest(self.receipt_path), result["statement_cap"]["sha256"])
        self.assertEqual([0, 1, 2, 3, 4, 5, 7, 8, 9], [job["plan_index"] for job in result["lean_jobs"]])

    def test_real_lean_failing_proof_does_not_run_exporter(self):
        lean = self.prepare_lean()
        plan = self.emit(lean=lean, bad_proof=True)
        with self.assertRaisesRegex(review.ReviewError, r"check \[5\] RootProof.lean failed"):
            self.execute(plan, lean)
        self.assertFalse((self.scratch / "stage1-effect-cases.json").exists())

    def test_real_exporter_rejects_wrong_case_order(self):
        lean = self.prepare_lean()
        plan = self.emit(lean=lean, flip_cases=True)
        with self.assertRaisesRegex(review.ReviewError, "Named Stage 1 exporter failed"):
            self.execute(plan, lean)
        self.assertFalse((self.scratch / "stage1-effect-cases.json").exists())

    def test_verified_c213_package_rejects_stale_compiled_bytes(self):
        lean = self.prepare_lean()
        plan = self.emit(lean=lean)
        self.write(self.package / "C213.olean", "stale C213\n")
        with self.assertRaisesRegex(review.ReviewError, "does not match its build receipt"):
            self.execute(plan, lean)


if __name__ == "__main__":
    unittest.main()
