"""No-Lean source planning fixtures; no checkout or release gate mutations."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import formal_source_plan as plan


class SourcePlanTests(unittest.TestCase):
    def test_literal_imports_and_unknown_shapes(self):
        text = '''module
/- ignore import Broken
   /- nested -/
-/
public meta import Lean.Data.Json.Basic -- embedded comment
import «unsupported»
import Readable

open Foo
import TooLate
'''
        self.assertEqual(([('Lean.Data.Json.Basic', 5), ('Readable', 7)], [6], [('TooLate', 10)]),
                         plan.import_lines(text))
        self.assertEqual({'A': ['Lean', 'B']}, plan.rule_imports(None, {'A': 'import Lean\nimport B\ndef xyz := 1'}))
        with self.assertRaisesRegex(ValueError, 'unsupported no-Lean import shape'):
            plan.rule_imports(None, {'A': 'import «unsupported»'})

    def test_exact_carrier_pins(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)
            path = repo / 'pins.json'
            captures = {'one.md': '1' * 64, 'two.md': '2' * 64}

            def actual(root):
                self.assertEqual(repo, root)
                return captures

            raw = json.dumps(captures).encode()
            path.write_bytes(raw)
            self.assertEqual((raw, captures), plan.validate_pins(repo, path, actual))
            for changed in ({'one.md': captures['one.md']}, captures | {'one.md': '3' * 64},
                            captures | {'unexpected.md': '3' * 64}):
                with self.subTest(pins=changed):
                    plan.json_file(path, changed)
                    with self.assertRaisesRegex(ValueError, 'Frozen Active carrier inventory differs'):
                        plan.validate_pins(repo, path, actual)
            for state in ('01_draft', '02_ready', '09_archived'):
                plan.json_file(path, {f'{state}/one.md': '1' * 64})
                with self.assertRaisesRegex(ValueError, 'Not a current'):
                    plan.validate_pins(repo, path, actual)
            path.write_text(f'{{"one.md":"{captures["one.md"]}","one.md":"{captures["one.md"]}"}}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Duplicate carrier pin'):
                plan.validate_pins(repo, path, actual)

    def test_producer_schedule_ignores_olean_and_module_prefix_matches(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo, scratch, out = (root / name for name in ('repo', 'scratch', 'plan'))
            repo.mkdir()
            scratch.mkdir()
            out.mkdir()
            (repo / 'Present.lean').write_text('def present := 1\n', encoding='utf-8')
            (scratch / 'Present.olean').touch()
            (scratch / 'Missing.olean').touch()
            (repo / 'Later.lean').write_text('def later := 1\n', encoding='utf-8')
            (repo / 'Check.lean').write_text(
                'import Later\nimport Present\nimport Missing\nimport C213\nimport C213Typo\n'
                'import Lean\nimport Lean.Wrong\n', encoding='utf-8',
            )
            plan.append_event(scratch, repo, scratch, 'verifier', 'Check.lean')
            plan.append_event(scratch, repo, scratch, 'verifier', '-o', scratch / 'Later.olean', 'Later.lean')
            steps, findings, _, roots = plan.get_steps(repo, scratch, out)
            self.assertEqual([], findings)
            findings = plan.check_schedule(steps, roots, {'C213'})
            self.assertEqual(['out-of-order', 'unscheduled-local', 'missing', 'missing', 'unknown'],
                             [x['code'] for x in findings])
            self.assertEqual(1, findings[0]['producer'])
            self.assertEqual(['out-of-order', 'unscheduled-local', 'missing', 'c213', 'missing', 'stdlib', 'unknown'],
                             [x['resolution'] for x in steps[0]['imports']])

    def test_policy_scope_and_bootstrap_barrier(self):
        scratch, policy = Path('/scratch'), Path('/scratch/policy')
        producer = {'index': 0, 'output_root': scratch, 'phase': 'bootstrap'}
        candidates = {'Bootstrap': [producer]}
        for phase, search, expected in (
            ('bootstrap', [scratch], ('out-of-order', 0)),
            ('policy', [policy], ('missing', None)),
            ('verifier', [scratch, policy], ('producer', 0)),
        ):
            with self.subTest(phase=phase):
                row = {'index': 1, 'phase': phase, 'search': search}
                self.assertEqual(expected, plan.resolution('Bootstrap', row, candidates, set(), set()))

    def test_healthy_pinned_plan_uses_emitted_producer(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo, scratch, out = (root / name for name in ('repo', 'scratch', 'plan'))
            repo.mkdir()
            scratch.mkdir()
            package = repo / 'active.md'
            package.write_text('active carrier fixture\n', encoding='utf-8')
            pin = root / 'pins.json'
            inventory = {package.name: plan.sha(package.read_bytes())}
            plan.json_file(pin, inventory)
            generated = scratch / 'Generated.lean'
            generated.write_text('import Lean\ndef emitted := 42\n', encoding='utf-8')
            (repo / 'Proof.lean').write_text('import Generated\n#guard emitted == 42\n', encoding='utf-8')
            with patch.object(plan, 'carrier_capture', return_value=inventory), patch.object(
                plan, 'c213_boundary', return_value=({'C213'}, 'package-receipt'),
            ):
                plan.begin(repo, scratch, out, pin)
                plan.append_event(scratch, repo, scratch, 'verifier', '-o', scratch / 'Generated.olean', generated)
                plan.append_event(scratch, repo, scratch, 'verifier', 'Proof.lean')
                self.assertEqual(0, plan.finish(repo, scratch, out, pin))
            payload = json.loads((out / 'plan.json').read_bytes())
            producer, consumer = payload['steps']
            self.assertFalse(payload['lean_executed'])
            self.assertEqual([], payload['findings'])
            self.assertEqual('generated:Generated.lean', producer['origin'])
            self.assertEqual(generated.read_bytes(), (out / producer['source']).read_bytes())
            self.assertEqual(producer['sha256'], plan.sha(generated.read_bytes()))
            self.assertEqual({'module': 'Generated', 'line': 1, 'resolution': 'producer', 'producer': 0},
                             consumer['imports'][0])

    def parser_fixture(self, root):
        root = root.resolve()
        repo, scratch, evidence = (root / name for name in ('repo', 'step-one', 'evidence'))
        for folder in (repo, scratch, evidence):
            folder.mkdir()
        driver, cap_only = (repo / name for name in ('StatementLimit.lean', 'CapOnly.lean'))
        generated = scratch / 'Deferred.lean'
        driver.write_bytes(b'import Lean\n')
        cap_only.write_bytes(b'def test := 1\n')
        pins = {'active.md': plan.sha(b'active carrier bytes')}
        pins_file = evidence / 'active-pins.json'
        plan.json_file(pins_file, pins)
        args = [f'--root={repo}', '--run', str(driver), str(cap_only), str(generated), str(cap_only)]
        plan.append_event(scratch, Path.cwd(), scratch, 'deferred', 'rust-emitter.py', generated)
        plan.append_event(scratch, Path.cwd(), scratch, 'parser-cap', *args)
        with patch.object(plan, 'carrier_capture', return_value=pins), patch.object(
            plan, 'c213_boundary', return_value=(set(), 'package-receipt'),
        ), patch.object(plan.subprocess, 'run') as lean:
            self.assertEqual(0, plan.finish(repo, scratch, evidence, pins_file))
            lean.assert_not_called()
        review_scratch = root / 'step-two'
        review_scratch.mkdir()
        emitted = review_scratch / generated.name
        emitted.write_bytes(b'def rustGenerated := 2\n')
        args[4] = str(emitted)
        return repo, review_scratch, evidence / 'plan.json', pins, args

    def test_parser_receipt_binds_actual_deferred_and_cap_only_sources(self):
        with TemporaryDirectory() as tmp:
            repo, scratch, path, pins, args = self.parser_fixture(Path(tmp))
            preflight = json.loads(path.read_bytes())['parser_cap']
            self.assertEqual(['$REPO/CapOnly.lean', '$SCRATCH/Deferred.lean', '$REPO/CapOnly.lean'],
                             [entry['path'] for entry in preflight['inputs']])
            self.assertIsNone(preflight['inputs'][1]['sha256'])
            self.assertEqual(plan.sha(b'def test := 1\n'), preflight['inputs'][0]['sha256'])
            with patch.object(plan, 'carrier_capture', return_value=pins), patch.object(
                plan.subprocess, 'run', return_value=SimpleNamespace(returncode=0),
            ) as lean:
                self.assertEqual(0, plan.review_parser(repo, scratch, path, '/lean', *args))
                lean.assert_called_once_with(['/lean', *args], check=False)
                receipt = json.loads(path.with_name(plan.PARSER_RECEIPT).read_bytes())
                self.assertEqual(plan.PARSER_SCHEMA, receipt['schema'])
                self.assertEqual(plan.sha(path.read_bytes()), receipt['plan_sha256'])
                self.assertEqual(pins, receipt['active_carriers'])
                self.assertEqual(plan.sha(b'def rustGenerated := 2\n'), receipt['inputs'][1]['sha256'])
                self.assertEqual(plan.roster_digest(receipt['inputs']), receipt['inputs_sha256'])
                with self.assertRaisesRegex(ValueError, 'fresh parser receipt'):
                    plan.review_parser(repo, scratch, path, '/lean', *args)

    def test_parser_refuses_changed_bytes_and_reordered_inputs_before_lean(self):
        with TemporaryDirectory() as tmp:
            repo, scratch, path, pins, args = self.parser_fixture(Path(tmp))
            with patch.object(plan, 'carrier_capture', return_value=pins), patch.object(plan.subprocess, 'run') as lean:
                with self.assertRaisesRegex(ValueError, 'Parser input 1 changed'):
                    plan.review_parser(repo, scratch, path, '/lean', *args[:3], args[4], args[3], args[5])
                (repo / 'CapOnly.lean').write_bytes(b'def drifted := 1\n')
                with self.assertRaisesRegex(ValueError, 'Parser input 1 bytes changed'):
                    plan.review_parser(repo, scratch, path, '/lean', *args)
                lean.assert_not_called()
                self.assertFalse(path.with_name(plan.PARSER_RECEIPT).exists())

    def test_parser_writes_no_receipt_on_rejected_cap_or_emission_drift(self):
        with TemporaryDirectory() as tmp:
            repo, scratch, path, pins, args = self.parser_fixture(Path(tmp))
            with patch.object(plan, 'carrier_capture', return_value=pins), patch.object(
                plan.subprocess, 'run', return_value=SimpleNamespace(returncode=19),
            ) as lean:
                self.assertEqual(19, plan.review_parser(repo, scratch, path, '/lean', *args))
                self.assertFalse(path.with_name(plan.PARSER_RECEIPT).exists())

                def change_during_parse(*_args, **_kwargs):
                    (scratch / 'Deferred.lean').write_bytes(b'def drifted := 2\n')
                    return SimpleNamespace(returncode=0)

                lean.side_effect = change_during_parse
                with self.assertRaisesRegex(ValueError, 'changed during parsing'):
                    plan.review_parser(repo, scratch, path, '/lean', *args)
                self.assertFalse(path.with_name(plan.PARSER_RECEIPT).exists())

    def test_captured_import_origin(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            carrier = root / 'atom.md'
            fragment = root / 'entry_identity.lean'
            text = 'import C215\nimport SolutionImports\ndef endpoint_id : String := "EP27"\n'
            carrier.write_text(f'## Formal Identity\n\n```lean\n{text}```\n', encoding='utf-8')
            fragment.write_text(text, encoding='utf-8')
            (root / 'import-rule.result').write_text(f'{fragment}:2: expected a component ID import\n', encoding='utf-8')
            plan.record_import_failures(root, str(carrier), fragment)
            entry = json.loads((root / 'import-findings.jsonl').read_bytes())
            self.assertEqual(('EP27', 5, 'import SolutionImports'),
                             (entry['endpoint_id'], entry['carrier_line'], entry['statement']))


if __name__ == '__main__':
    unittest.main()
