"""Exercise C96's Studio handoff through the existing C61 lint command."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from LAYER_1_TEST_GATES_C96 import boundary_lint, studio_boundary_inputs

_STUDIO = "ENGINE_STUDIO_C200"
_TOOLS = f"{_STUDIO}/TOOLS_C205"
_LIFECYCLE = f"{_TOOLS}/ATOM_REVISION_LIFECYCLE_TOOLS_C218"
_RUNTIME = f"{_STUDIO}/ENGINE_RUNTIME_C201"
_LOADERS = f"{_STUDIO}/SOURCE_LOADERS_C203"
_LOADER = f"{_LOADERS}/ANECHOIC_LOADER_C211"
_TEMPLATES = (
    "project_declaration",
    "component_declaration",
    "declared_package",
    "import_declaration",
)


def _model():
    refs = [
        {"id": name, "address": f"Graph/Declaration/{name}"}
        for name in _TEMPLATES
    ]
    return {
        "templates": [
            {**ref, "scope": "project", "sections": ["Formal Identity"]}
            for ref in refs
        ],
        "canonical_model_schema": {
            "structure_model": {"identity_templates": refs}
        },
        "nodes": [
            {
                "parent": "Component.Parameters",
                "label": "Order",
                "value_constraints": {},
            }
        ],
        "component_parameter_profiles": [
            {
                "ordered": False,
                "has_number": False,
                "execution": None,
                "runtime_role": None,
            }
        ],
    }


def _json_file(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return sha256(path.read_bytes()).hexdigest()


def _carrier(
    root,
    location,
    identifier,
    template,
    parent,
    primary,
    identity,
    companion,
    values,
    access=None,
):
    path = root / location
    path.parent.mkdir(parents=True, exist_ok=True)
    text = (
        f"---\natom_family: SPEC\natom_id: {identifier}\ncontainer:\n  component: {parent}\n"
        f"context:\n  template: {template}\n  viewpoint: SWE\nstate:\n  status: active\n  version: 1\n---\n"
        f"\n## Summary\n\nFixture\n\n## Formal Identity\n\n```lean\nimport Lean\n\nopen Lean\n\n"
        f"def {primary} : Lean.Json := json% {json.dumps(identity)}\n\n"
        f"def {companion} : Lean.Json := json% {json.dumps(values)}\n```\n"
    )
    if access is not None:
        text += f"\n## Formal Access\n\n```lean\ndef access : Lean.Json := json% {json.dumps(access)}\n```\n"
    path.write_text(text, encoding="utf-8")
    return sha256(path.read_bytes()).hexdigest()


def _studio_fixture(tmp_path):
    root = tmp_path.resolve()
    control = "_anechoic_fixture"
    project = "AN-S-1-SWE-PROJECT_DECLARATION--fixture.md"
    pinned = {
        project: _carrier(
            root,
            project,
            "AN-S-1",
            "project_declaration",
            "C00",
            "projectIdentity",
            {"id": "C00", "name": "Fixture"},
            "projectStartupSettings",
            {
                "name": "Fixture",
                "parameters": {"root": {"prefix": "underscore"}},
            },
        )
    }
    for cid, name, parent, access in (
        ("C200", "Studio", "C00", None),
        ("C201", "Runtime", "C200", None),
        ("C203", "Source Loaders", "C200", None),
        ("C205", "Tools", "C200", None),
        ("C211", "ANECHOIC Loader", "C203", None),
        ("C218", "Lifecycle", "C205", None),
        ("C14", "Shared", "C00", {"code": {"exports": {}}}),
    ):
        carrier = f"{control}/01_TIER_1_ARCHITECTURE/AN-S-{cid[1:]}-SWE-COMPONENT_DECLARATION--{name}.md"
        pinned[carrier] = _carrier(
            root,
            carrier,
            f"AN-S-{cid[1:]}",
            "component_declaration",
            parent,
            "componentIdentity",
            {
                "id": cid,
                "name": name,
                "parent": parent,
                "parameters": {"order": {"ordered": False}},
            },
            "componentPlacement",
            {
                "component_id": cid,
                "name": name,
                "layer": 4,
                "viewpoint_whitelist": ["SWE"],
            },
            access,
        )
    source = root / _RUNTIME / "caller__shared.py"
    provider = root / "SHARED_C14" / "provider__public.py"
    for folder in (_LIFECYCLE, _LOADER):
        entry = root / folder / "entry__public.py"
        entry.parent.mkdir(parents=True)
        entry.write_text("pass\n", encoding="utf-8")
    for path in (source, provider):
        path.parent.mkdir(parents=True)
    source.write_text("import SHARED_C14.provider__public\n", encoding="utf-8")
    provider.write_text("value = 42\n", encoding="utf-8")
    model = root / "model.json"
    digest = _json_file(model, _model())
    map_path = root / "inventory.json"
    _json_file(map_path, pinned)
    (root / _STUDIO / "PROCESSORS_C204").mkdir()
    fixture = root, model, digest, map_path, root / "realization.json", source
    _generate(fixture)
    return fixture


def _generate(studio):
    root, model, digest, carriers, realization, _ = studio
    _json_file(
        realization,
        studio_boundary_inputs.generate_realization(
            root, model, digest, carriers
        ),
    )


def _lint(studio, *, flags=True, state=False):
    root, model, digest, carriers, declarations, *_ = studio
    args = [
        "--import-component",
        "C200",
        "--state-severity",
        "error" if state else "off",
        "--report",
    ]
    if state:
        args.append("--require-state")
    if flags:
        args += [
            "--studio-boundary-model",
            str(model),
            "--studio-boundary-model-sha256",
            digest,
            "--studio-boundary-carriers",
            str(carriers),
            "--studio-boundary-realization",
            str(declarations),
        ]
    framework = boundary_lint._ENGINE.parent
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            map(
                str,
                (
                    framework,
                    framework / "LAYER_5_QUALITY_ASSURANCE_C223",
                ),
            )
        ),
    }
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "LAYER_5_QUALITY_ASSURANCE_C223.LAYER_1_TEST_GATES_C96.boundary_lint",
            str(root),
            *args,
        ],
        cwd=framework,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _add_endpoint(studio, owner):
    root, _, _, map_path, *_ = studio
    inventory = json.loads(map_path.read_text())
    carrier = (
        "_anechoic_fixture/AN-S-7-SWE-DECLARED_PACKAGE--fixture-endpoint.md"
    )
    inventory[carrier] = _carrier(
        root,
        carrier,
        "AN-S-7",
        "declared_package",
        owner,
        "endpointIdentity",
        {"id": "EP7", "name": "fixture_endpoint", "owner": owner},
        "endpointPlacement",
        {},
    )
    _json_file(map_path, inventory)
    _generate(studio)


class StudioBoundaryInputTests(unittest.TestCase):
    def setUp(self):
        self.studio = _studio_fixture(
            Path(self.enterContext(TemporaryDirectory()))
        )

    def test_resolved_studio_to_shared_import_is_a_c61_error(self):
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('[["code_access", "error", 1]]', result.stdout)
        self.assertIn(
            "import denied: SHARED_C14.provider__public", result.stderr
        )
        self.assertIn('"resolved_internal_imports": 1', result.stderr)
        self.assertIn('"project": "AN-S-1@1"', result.stderr)

    def _check_group_entry(self, owner, folder):
        _add_endpoint(self.studio, owner)
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(
            f"entry in {folder}, found 0; direct C214 endpoints: EP7",
            result.stderr,
        )
        self.assertIn(
            "import denied: SHARED_C14.provider__public", result.stderr
        )

        (self.studio[0] / folder / "defining__shared.py").write_text(
            "pass\n", encoding="utf-8"
        )
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            "import denied: SHARED_C14.provider__public", result.stderr
        )

    def test_studio_group_with_direct_endpoint_requires_own_entry(self):
        self._check_group_entry("C200", _STUDIO)

    def test_loaders_group_with_direct_endpoint_requires_own_entry(self):
        self._check_group_entry("C203", _LOADERS)

    def test_tools_group_with_direct_endpoint_requires_own_entry(self):
        self._check_group_entry("C205", _TOOLS)

    def _check_child_entry(self, owner):
        _add_endpoint(self.studio, owner)
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('"endpoints": 1', result.stderr)
        self.assertIn(
            "import denied: SHARED_C14.provider__public", result.stderr
        )

    def test_loader_child_endpoint_does_not_require_parent_entry(self):
        self._check_child_entry("C211")

    def test_lifecycle_child_endpoint_does_not_require_parent_entry(self):
        self._check_child_entry("C218")

    def test_grouping_binds_the_exact_component_path(self):
        realization = self.studio[4]
        generated = json.loads(realization.read_bytes())
        generated["bindings"][_TOOLS] = "C218"
        generated["bindings"][_LIFECYCLE] = "C205"
        _json_file(realization, generated)
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Generated Studio realization differs", result.stderr)

    def test_incomplete_coverage_does_not_report_clean(self):
        self.studio[-1].write_text(
            "import SHARED_C14.provider__public\nimport unresolved_fixture\n",
            encoding="utf-8",
        )
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(
            "incomplete Studio import resolution: unresolved_fixture",
            result.stderr,
        )
        self.assertIn(
            "import denied: SHARED_C14.provider__public", result.stderr
        )

    def test_missing_realization_never_falls_back_to_legacy(self):
        self.studio[4].unlink()
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("realization.json", result.stderr)
        self.assertNotIn("ANECHOIC_STUDIO_BOUNDARY_INPUTS", result.stderr)
        result = _lint(self.studio, flags=False)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Studio Static requires", result.stderr)

    def test_carrier_drift_is_a_preparation_error(self):
        root = self.studio[0]
        path = next(root.glob("*-PROJECT_DECLARATION--*.md"))
        path.write_bytes(path.read_bytes() + b"\n")
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Frozen C214 carrier inventory differs", result.stderr)

    def test_model_sha256_mismatch_is_a_preparation_error(self):
        model = self.studio[1]
        model.write_bytes(model.read_bytes() + b"\n")
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Model SHA-256 differs", result.stderr)

    @unittest.skipUnless(
        shutil.which(os.getenv("LEAN_BIN") or "lean"), "Lean is required"
    )
    def test_c35_state_authority_binds_only_the_realized_lifecycle(self):
        root, _, _, pins, _, caller = self.studio
        shared = root / "LAYER_4_ENGINE_STUDIO_C14"
        (root / "SHARED_C14").rename(shared)
        caller.write_text(
            "import LAYER_4_ENGINE_STUDIO_C14.provider__public\n",
            encoding="utf-8",
        )
        lifecycle = shared / (
            "FEATURE_PROGRAMMATIC/FEATURE_TOOLS/FEATURE_GROUP_SINGLE_ACTIONS_C31/"
            "ATOM_LIFECYCLE_C35/sources/source_binding.py"
        )
        framework = boundary_lint._ENGINE.parent
        lifecycle.parent.mkdir(parents=True)
        relative = lifecycle.relative_to(root)
        shutil.copyfile(framework / relative, lifecycle)
        denial = "state read denied in query_reader (lifecycle_query_reader)"
        _generate(self.studio)
        before = _lint(self.studio, state=True)
        self.assertIn(f"{relative}:28: {denial}", before.stderr)

        control = root / "_anechoic_fixture"
        native_parent = control / studio_boundary_inputs._C35_NATIVE_PARENT
        (native_parent / "FEATURE_GROUP_ATOM_ACTIONS_C35").mkdir(parents=True)
        carrier_path = studio_boundary_inputs._C35_STATE_CARRIER
        carrier = control / carrier_path
        carrier.parent.mkdir()
        shutil.copyfile(
            framework / "_anechoic_anechoic" / carrier_path, carrier
        )
        _json_file(pins, studio_boundary_inputs.capture_carrier_digests(root))
        _generate(self.studio)
        after = _lint(self.studio, state=True)
        self.assertIn(
            '["state_boundaries", "error", 0]', after.stdout, after.stderr
        )
        self.assertNotIn(f"{relative}:28: {denial}", after.stderr)
        self.assertIn('"state_authority": "AN-S-3076@12"', after.stderr)

        sibling = shared / "sibling.py"
        shutil.copyfile(lifecycle, sibling)
        outside = _lint(self.studio, state=True)
        self.assertIn(
            f"{sibling.relative_to(root)}:28: {denial}", outside.stderr
        )
        self.assertNotIn(f"{relative}:28: {denial}", outside.stderr)
        self.assertIn('["state_boundaries", "error", 1]', outside.stdout)

        carrier.write_bytes(
            carrier.read_bytes().replace(
                b"'lifecycle_query_reader': 'rw'",
                b"'lifecycle_query_reader': 'w'",
            )
        )
        drift = _lint(self.studio, state=True)
        self.assertEqual(drift.returncode, 2)
        self.assertIn("Frozen C214 carrier inventory differs", drift.stderr)

        _json_file(pins, studio_boundary_inputs.capture_carrier_digests(root))
        _generate(self.studio)
        narrowed = _lint(self.studio, state=True)
        self.assertIn(f"{relative}:28: {denial}", narrowed.stderr)
        self.assertIn('["state_boundaries", "error", 1]', narrowed.stdout)

    def test_generated_input_cannot_add_code_access(self):
        realization = self.studio[4]
        generated = json.loads(realization.read_bytes())
        generated["code"] = {"imports": {"only": ["siblings"]}}
        _json_file(realization, generated)
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Generated Studio realization differs", result.stderr)

    def test_ambiguous_component_is_refused(self):
        duplicate = self.studio[0] / _STUDIO / "OTHER_RUNTIME_C201"
        duplicate.mkdir()
        (duplicate / "runtime__shared.py").write_text(
            "pass\n", encoding="utf-8"
        )
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Ambiguous Component path: C201", result.stderr)

    def test_missing_component_cannot_be_silently_attributed_to_its_parent(
        self,
    ):
        (self.studio[0] / _TOOLS / "tools__shared.py").write_text(
            "pass\n", encoding="utf-8"
        )
        (self.studio[0] / _LIFECYCLE / "entry__public.py").unlink()
        result = _lint(self.studio)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(
            "Missing Studio Component realization: C218", result.stderr
        )


class LegacyBoundaryInputTests(unittest.TestCase):
    def test_legacy_inputs_still_route_through_c75(self):
        tmp_path = Path(self.enterContext(TemporaryDirectory()))
        commands = []

        def request(command, options):
            commands.append((command[0], options))
            if command == (boundary_lint._COMPILER,):
                return {
                    "control_root": str(tmp_path),
                    "structure": {},
                    "config": {},
                }
            return 0, []

        with patch.object(boundary_lint, "_request", request):
            result = boundary_lint._analyze(
                tmp_path, "C14", False, False, False
            )
        self.assertEqual(result, (0, 0, 0))
        self.assertEqual(
            commands[0][1]["operation"], "compile_static_structure"
        )
        self.assertEqual(commands[1][1]["import_component"], "C14")
