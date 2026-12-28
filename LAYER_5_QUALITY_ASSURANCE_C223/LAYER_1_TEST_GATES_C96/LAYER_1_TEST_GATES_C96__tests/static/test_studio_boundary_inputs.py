"""Exercise C96's Studio handoff through the existing C61 lint command."""

import json
import os
import subprocess
import sys
from hashlib import sha256

import pytest
from LAYER_1_TEST_GATES_C96 import boundary_lint, studio_boundary_inputs

_STUDIO = "ENGINE_STUDIO_C200"
_TOOLS = f"{_STUDIO}/TOOLS_C205"
_LIFECYCLE = f"{_TOOLS}/ATOM_REVISION_LIFECYCLE_TOOLS_C218"
_RUNTIME = f"{_STUDIO}/ENGINE_RUNTIME_C201"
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


@pytest.fixture
def studio(tmp_path):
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
        ("C205", "Tools", "C200", None),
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
    tool = root / _LIFECYCLE / "tool__public.py"
    for path in (source, provider, tool):
        path.parent.mkdir(parents=True)
    tool.write_text("pass\n", encoding="utf-8")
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
        studio_boundary_inputs.generate_realization(root, model, digest, carriers),
    )


def _lint(studio, *, flags=True):
    root, model, digest, carriers, declarations, *_ = studio
    args = [
        "--import-component",
        "C200",
        "--state-severity",
        "off",
        "--report",
    ]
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


def test_resolved_studio_to_shared_import_is_a_c61_error(studio):
    result = _lint(studio)
    assert result.returncode == 1, result.stderr
    assert '[["code_access", "error", 1]]' in result.stdout
    assert "import denied: SHARED_C14.provider__public" in result.stderr
    assert '"resolved_internal_imports": 1' in result.stderr
    assert '"project": "AN-S-1@1"' in result.stderr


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


@pytest.mark.parametrize(
    ("owner", "folder"), [("C200", _STUDIO), ("C205", _TOOLS)]
)
def test_group_with_a_direct_endpoint_requires_its_own_entry(
    studio, owner, folder
):
    _add_endpoint(studio, owner)
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert (
        f"entry in {folder}, found 0; direct C214 endpoints: EP7"
        in result.stderr
    )
    assert "import denied: SHARED_C14.provider__public" in result.stderr

    (studio[0] / folder / "defining__shared.py").write_text(
        "pass\n", encoding="utf-8"
    )
    result = _lint(studio)
    assert result.returncode == 1, result.stderr
    assert "import denied: SHARED_C14.provider__public" in result.stderr


def test_child_endpoint_does_not_require_a_parent_entry(studio):
    _add_endpoint(studio, "C218")
    result = _lint(studio)
    assert result.returncode == 1, result.stderr
    assert '"endpoints": 1' in result.stderr
    assert "import denied: SHARED_C14.provider__public" in result.stderr


def test_grouping_binds_the_exact_component_path(studio):
    realization = studio[4]
    generated = json.loads(realization.read_bytes())
    generated["bindings"][_TOOLS] = "C218"
    generated["bindings"][_LIFECYCLE] = "C205"
    _json_file(realization, generated)
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "Generated Studio realization differs" in result.stderr


def test_incomplete_coverage_does_not_report_clean(studio):
    studio[-1].write_text(
        "import SHARED_C14.provider__public\nimport unresolved_fixture\n",
        encoding="utf-8",
    )
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert (
        "incomplete Studio import resolution: unresolved_fixture"
        in result.stderr
    )
    assert "import denied: SHARED_C14.provider__public" in result.stderr


def test_missing_realization_never_falls_back_to_legacy(studio):
    studio[4].unlink()
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "realization.json" in result.stderr
    assert "ANECHOIC_STUDIO_BOUNDARY_INPUTS" not in result.stderr
    result = _lint(studio, flags=False)
    assert result.returncode == 2, result.stderr
    assert "Studio Static requires" in result.stderr


def test_carrier_drift_is_a_preparation_error(studio):
    root = studio[0]
    path = next(root.glob("*-PROJECT_DECLARATION--*.md"))
    path.write_bytes(path.read_bytes() + b"\n")
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "Frozen C214 carrier inventory differs" in result.stderr


def test_model_sha256_mismatch_is_a_preparation_error(studio):
    model = studio[1]
    model.write_bytes(model.read_bytes() + b"\n")
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "Model SHA-256 differs" in result.stderr


def test_generated_input_cannot_add_code_access(studio):
    realization = studio[4]
    generated = json.loads(realization.read_bytes())
    generated["code"] = {"imports": {"only": ["siblings"]}}
    _json_file(realization, generated)
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "Generated Studio realization differs" in result.stderr


def test_ambiguous_component_is_refused(studio):
    duplicate = studio[0] / _STUDIO / "OTHER_RUNTIME_C201"
    duplicate.mkdir()
    (duplicate / "runtime__shared.py").write_text("pass\n", encoding="utf-8")
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "Ambiguous Component path: C201" in result.stderr


def test_missing_component_cannot_be_silently_attributed_to_its_parent(studio):
    (studio[0] / _TOOLS / "tools__shared.py").write_text("pass\n", encoding="utf-8")
    (studio[0] / _LIFECYCLE / "tool__public.py").unlink()
    result = _lint(studio)
    assert result.returncode == 2, result.stderr
    assert "Missing Studio Component realization: C218" in result.stderr


def test_legacy_inputs_still_route_through_c75(tmp_path, monkeypatch):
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

    monkeypatch.setattr(boundary_lint, "_request", request)
    assert boundary_lint._analyze(tmp_path, "C14", False, False, False) == (
        0,
        0,
        0,
    )
    assert commands[0][1]["operation"] == "compile_static_structure"
    assert commands[1][1]["import_component"] == "C14"
