"""Build Static-only C30 inputs from pinned C214 inputs, not a published graph.

The carrier input pins Active source bytes. The generated realization input
records C214 Component and Endpoint identities against captured source folders.
Neither input supplies policy: use authored boundaries in the pinned Active
carriers and the checker's existing Package defaults.
"""

import json
import os
import re
import sys
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.project_discovery import (
    literal_settings,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214.regular_structure import (
    identity_row,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214.structure_engine__shared import (
    compile_structure,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.FEATURE_TOOLS.ADAPTERS_C30.carriers.content.carrier_read__pub import (
    parse_carrier,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.FEATURE_TOOLS.ADAPTERS_C30.settings.selection.project_realization_options import (
    realization_options,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.FEATURE_TOOLS.ADAPTERS_C30.structure.code_access_rules__pub import (
    parse_code_access,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.FEATURE_TOOLS.ADAPTERS_C30.structure.components.component_manifest__pub import (
    parse_component_manifest_fields,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.FEATURE_TOOLS.ADAPTERS_C30.structure.structure__shared import (
    parse_structure,
    realization_component_paths,
)

STUDIO_PATH = "ENGINE_STUDIO_C200"
# This legacy Component still owns lifecycle state in the shared source tree.
# Keep its state authority separate from the C214 Component/Endpoint roster.
_C35_NATIVE_PARENT = (
    "LAYER_4_ENGINE_STUDIO_C14/FEATURE_PROGRAMMATIC_C15/FEATURE_TOOLS_C16/"
    "FEATURE_GROUP_SINGLE_ACTIONS_C31"
)
_C35_SOURCE = (
    "LAYER_4_ENGINE_STUDIO_C14/FEATURE_PROGRAMMATIC/FEATURE_TOOLS/"
    "FEATURE_GROUP_SINGLE_ACTIONS_C31/ATOM_LIFECYCLE_C35"
)
_C35_STATE_CARRIER = (
    f"{_C35_NATIVE_PARENT}/01_TIER_1_ARCHITECTURE/"
    "AN-S-3076-SPEC-COMPONENT_MANIFEST--declare-atom-actions.md"
)
_C35_NATIVE = f"{_C35_NATIVE_PARENT}/FEATURE_GROUP_ATOM_ACTIONS_C35"
_STAGE_ONE_GROUPS = {
    "C200": (STUDIO_PATH, "C00"),
    "C203": (f"{STUDIO_PATH}/SOURCE_LOADERS_C203", "C200"),
    "C205": (f"{STUDIO_PATH}/TOOLS_C205", "C200"),
}
_MARKERS = {
    "PROJECT_DECLARATION": "project_declaration",
    "COMPONENT_DECLARATION": "component_declaration",
    "DECLARED_PACKAGE": "declared_package",
    "IMPORT_MANIFEST": "import_declaration",
    "IMPORT_DECLARATION": "import_declaration",
    "COMPONENT_SEED_DECLARATION": "component_seed_declaration",
    "COMPONENT_SEED": "component_seed_declaration",
}
_FILENAME = re.compile(r"-(" + "|".join(_MARKERS) + r")--")
_DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Carrier:
    path: str
    ref: str
    digest: str
    template: str
    parent: str | None
    body: str

    def section(self, name):
        parts = self.body.split(f"\n## {name}\n")
        if len(parts) > 2:
            raise ValueError(f"Repeated {name} in {self.path}")
        return (
            parts[1].split("\n## ", 1)[0].strip() if len(parts) == 2 else None
        )

    def row(self):
        row = identity_row(
            {
                "source": self.path,
                "template": self.template,
                "carrier_parent": self.parent,
                "formal_identity": self.section("Formal Identity"),
                "formal_endpoints": self.section("Formal Endpoints"),
            }
        )
        if self.template != "project_declaration":
            row["carrier_parent"] = self.parent
        return row

    def record(self):
        return {"ref": self.ref, "sha256": self.digest}


def _json(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(pairs) != len(result):
            raise ValueError("Duplicate JSON key in Studio boundary inputs")
        return result

    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise ValueError("Invalid JSON Studio boundary input") from error


def _sha(raw):
    return sha256(raw).hexdigest()


def _local(root, relative, *, directory=False):
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError("Expected a canonical checkout-relative path")
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or relative != path.as_posix():
        raise ValueError(
            f"Expected a canonical checkout-relative path: {relative}"
        )
    full = root / path
    if full.resolve(strict=True) != full or not (
        full.is_dir() if directory else full.is_file()
    ):
        raise ValueError(f"Invalid Studio boundary input path: {relative}")
    return full


def _carrier(root, path, template):
    relative = path.relative_to(root).as_posix()
    raw = _local(root, relative).read_bytes()
    parsed = parse_carrier(raw, path)
    header = parsed.metadata
    state = header.get("state", {})
    if state.get("status") != "active":
        return None
    identity, version = header.get("atom_id"), state.get("version")
    authored_template = header.get("context", {}).get("template")
    if authored_template == "import_manifest":
        authored_template = "import_declaration"
    if template == "component_manifest":
        _validate_c35_header(header, relative)
    if (
        header.get("atom_family") != "SPEC"
        or authored_template != template
        or not isinstance(identity, str)
        or not identity
        or type(version) is not int
        or version < 1
    ):
        raise ValueError(f"Invalid Active {template} header: {relative}")
    parent = header.get("container", {}).get("component")
    return Carrier(
        relative,
        f"{identity}@{version}",
        _sha(raw),
        template,
        parent,
        parsed.body,
    )


def _validate_c35_header(header, relative):
    if (
        header.get("atom_id") != "AN-S-3076"
        or type(header.get("tier")) is not int
        or header["tier"] != 1
        or header.get("context", {}).get("viewpoint") != "SPEC"
        or header.get("container") != {"component": "C31"}
    ):
        raise ValueError(f"Invalid C35 state authority header: {relative}")


def _paths(control):
    def propagate(error):
        raise error

    for folder, dirs, files in os.walk(control, onerror=propagate):
        dirs.sort()
        for name in sorted(files):
            if name.endswith(".md") and (match := _FILENAME.search(name)):
                yield Path(folder) / name, _MARKERS[match[1]]


def _capture_inventory(root):
    projects = [
        carrier
        for path in sorted(root.glob("*-PROJECT_DECLARATION--*.md"))
        if (carrier := _carrier(root, path, "project_declaration")) is not None
    ]
    if len(projects) != 1:
        raise ValueError(
            "Studio boundary needs exactly one Active root Project Declaration"
        )
    project = projects[0]
    identity, settings = literal_settings(project.body)
    parameters = settings.get("parameters", {})
    name = identity.get("name")
    marker = {"underscore": "_", "dot": "."}.get(
        parameters.get("root", {}).get("prefix")
    )
    if (
        identity.get("id") != "C00"
        or not isinstance(name, str)
        or not name.isidentifier()
        or name != settings.get("name")
        or not marker
    ):
        raise ValueError("Invalid Studio Project identity or control root")
    control = _local(
        root, f"{marker}anechoic_{name.casefold()}", directory=True
    )
    carriers = {project.path: project}
    for path, template in _paths(control):
        carrier = _carrier(root, path, template)
        if carrier is not None:
            carriers[carrier.path] = carrier
    state_path = control / _C35_STATE_CARRIER
    if state_path.exists() or state_path.is_symlink():
        carrier = _carrier(root, state_path, "component_manifest")
        if carrier is not None:
            carriers[carrier.path] = carrier
    if len({c.ref.split("@")[0] for c in carriers.values()}) != len(carriers):
        raise ValueError("Duplicate Active C214 carrier identity")
    if any(
        c.template == "component_seed_declaration" for c in carriers.values()
    ):
        raise ValueError(
            "Active Component Seed needs a C30 seed projection; not a C214 Endpoint"
        )
    return control, project, parameters, carriers


def capture_carrier_digests(root):
    """Pin the Active C214 carriers and the separate C35 state authority."""
    *_, carriers = _capture_inventory(root)
    return {path: carrier.digest for path, carrier in carriers.items()}


def _inventory(root, pinned):
    if (
        not isinstance(pinned, dict)
        or not pinned
        or any(
            not isinstance(digest, str) or not _DIGEST.fullmatch(digest)
            for digest in pinned.values()
        )
    ):
        raise ValueError(
            "Expected pinned checkout-relative carrier SHA-256 map"
        )
    captured = _capture_inventory(root)
    actual = {path: carrier.digest for path, carrier in captured[3].items()}
    if actual != pinned:
        drift = sorted(
            path
            for path in actual.keys() | pinned.keys()
            if actual.get(path) != pinned.get(path)
        )
        raise ValueError(
            f"Frozen C214 carrier inventory differs: {', '.join(drift)}"
        )
    return captured


def _literal(section, opening):
    if (
        section is None
        or not section.startswith(opening)
        or not section.endswith("\n```")
    ):
        return None
    return _json(section[len(opening) : -4])


def _component_fields(cid, compiled, carrier):
    fields = {"name": compiled["name"]}
    section = carrier.section("Formal Identity")
    _, separator, placement_body = section.partition(
        "\n\ndef componentPlacement : Lean.Json := json% "
    )
    placement = (
        _json(placement_body.removesuffix("\n```")) if separator else None
    )
    if placement is not None:
        if not isinstance(placement, dict) or (
            placement.get("component_id"),
            placement.get("name"),
        ) != (cid, fields["name"]):
            raise ValueError(
                f"Component placement identity differs: {carrier.path}"
            )
        for key in ("layer", "viewpoint_whitelist"):
            fields[key] = placement[key]
    elif section.startswith("```lean\nimport StudioComponentIdentity\n"):
        layer = re.search(
            r"^  layer := (none|some [0-9]+)$", section, re.MULTILINE
        )
        viewpoints = re.search(
            r"^  viewpoint_whitelist := (\[[^\n]*\])$", section, re.MULTILINE
        )
        if layer is None or viewpoints is None:
            raise ValueError(
                f"Missing typed Component placement: {carrier.path}"
            )
        fields["layer"] = None if layer[1] == "none" else int(layer[1][5:])
        fields["viewpoint_whitelist"] = _json(viewpoints[1])
    else:
        raise ValueError(
            f"Missing literal Component placement: {carrier.path}"
        )
    if (
        (
            fields["layer"] is not None
            and (type(fields["layer"]) is not int or fields["layer"] < 0)
        )
        or not isinstance(fields["viewpoint_whitelist"], list)
        or any(
            not isinstance(flag, str) for flag in fields["viewpoint_whitelist"]
        )
    ):
        raise ValueError(f"Invalid Component placement: {carrier.path}")
    if carrier.section("Component Boundaries") or carrier.section(
        "Formal Boundaries"
    ):
        raise ValueError(
            f"Unsupported existing boundaries in Studio Structure: {carrier.path}"
        )
    access = _literal(
        carrier.section("Formal Access"),
        "```lean\ndef access : Lean.Json := json% ",
    )
    if access is not None:
        parse_code_access(access)
        fields["boundaries"] = access
    return fields


def _config(root, parameters):
    runtime = parameters.get("runtime", {})
    authored = runtime.get("iwe_console", runtime.get("workbench", {}))
    config = authored.get("import_graph", {})
    if not isinstance(config, dict):
        raise ValueError("Studio Static requires enabled import graph options")
    roots = config.get("python_roots", [".", f"{STUDIO_PATH}/PROCESSORS_C204"])
    if (
        not isinstance(roots, list)
        or not all(isinstance(path, str) for path in roots)
        or "." not in roots
        or len(set(roots)) != len(roots)
    ):
        raise ValueError(
            "Studio Static needs explicit Python roots, including the checkout root"
        )
    for path in roots:
        _local(root, path, directory=True)
    config = {**config, "python_roots": roots}
    realization_options(root, {"import_graph": config})
    return config


def _studio_scope(components):
    if "C200" not in components or components["C200"]["parent"] != "C00":
        raise ValueError("C214 did not establish C200 as a root Component")
    scope = {"C200"}
    while True:
        descendants = {
            cid for cid, item in components.items() if item["parent"] in scope
        }
        if descendants <= scope:
            return scope
        scope.update(descendants)


def _resolve_bindings(root, inputs, folders):
    structure = inputs["structure"]
    components = structure["components"]
    scope = _studio_scope(components)
    policy_owners = {
        cid
        for cid, item in components.items()
        if "code" in item["fields"].get("boundaries", {})
    }
    snapshot = parse_structure(json.dumps(structure).encode())
    owners = realization_component_paths(
        root, inputs["control_root"], snapshot, folders
    )
    required = scope | policy_owners
    bindings = {path: cid for path, cid in owners.items() if cid in required}
    if missing := required.difference(bindings.values()):
        raise ValueError(
            f"Missing Studio Component realization: {', '.join(sorted(missing))}"
        )
    for path, cid in sorted(bindings.items()):
        if (cid in scope) != PurePosixPath(path).is_relative_to(STUDIO_PATH) or (
            cid == "C200" and path != STUDIO_PATH
        ):
            raise ValueError(
                f"Studio Static Component path is out of scope: {cid} {path}"
            )
    return bindings


def _grouping_endpoints(components, bindings, endpoints):
    # AN-S-4837@7: C61 can defer an empty folder; only C214 knows whether
    # the folder owns a direct endpoint. Bind the exact ID, path, and parent.
    direct = {}
    for cid, (path, parent) in _STAGE_ONE_GROUPS.items():
        if bindings.get(path) != cid or components[cid]["parent"] != parent:
            raise ValueError(
                f"C214 did not bind Studio grouping {cid} to {path}"
            )
        owned = sorted(
            eid for eid, row in endpoints.items() if row["owner"] == cid
        )
        if owned:
            direct[path] = owned
    return direct


def prepare(root, model_path, model_digest, carrier_path):
    """Compile the pinned Active declarations and validate the resulting C30 input."""
    model_bytes = model_path.read_bytes()
    if (
        not _DIGEST.fullmatch(model_digest)
        or _sha(model_bytes) != model_digest
    ):
        raise ValueError(
            "Studio Static Model SHA-256 differs from the admitted input"
        )
    control, root_carrier, parameters, carriers = _inventory(
        root, _json(carrier_path.read_bytes())
    )
    model = _json(model_bytes)
    if not isinstance(model, dict) or "canonical_model_schema" not in model:
        raise ValueError(
            "Studio Static requires an admitted canonical C213 Model"
        )
    state_carrier = carriers.get(f"{control.name}/{_C35_STATE_CARRIER}")
    project, compiled, endpoints, warnings = compile_structure(
        model,
        [
            carrier.row()
            for carrier in carriers.values()
            if carrier is not state_carrier
        ],
    )
    if (
        project is None
        or project.get("source") != root_carrier.path
        or warnings
    ):
        raise ValueError(f"C214 refused Studio Static Structure: {warnings}")
    components = {}
    for cid, identity in sorted(compiled.items()):
        carrier = carriers[identity["source"]]
        components[cid] = {
            **carrier.record(),
            "parent": identity["parent"],
            "fields": _component_fields(cid, identity, carrier),
            "source_path": (root / carrier.path)
            .relative_to(control)
            .as_posix(),
        }
    config = _config(root, parameters)
    layout = (
        {"project": {"folder_layout": parameters["folder_layout"]}}
        if "folder_layout" in parameters
        else {}
    )
    structure = {
        "model_sha256": model_digest,
        "project": {**root_carrier.record(), "parameters": layout},
        "components": components,
        "packages": {},  # C214 Endpoints are not C30 Component Seeds.
    }
    serialized = json.dumps(
        structure, sort_keys=True, separators=(",", ":")
    ).encode()
    return {
        "control_root": str(control),
        "structure": structure,
        "config": config,
        "_endpoints": endpoints,
        "_state_carrier": state_carrier,
        "evidence": {
            "model_sha256": model_digest,
            "carrier_inventory_sha256": _sha(
                json.dumps(
                    {
                        path: carrier.digest
                        for path, carrier in carriers.items()
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ),
            "project": root_carrier.ref,
            "structure_sha256": _sha(serialized),
            "python_roots": config["python_roots"],
            "components": len(components),
            "endpoints": len(endpoints),
            "carriers": len(carriers),
        },
    }


def _c35_state_authority(root, inputs, sources, bindings):
    carrier = inputs.pop("_state_carrier")
    if carrier is None or not any(
        PurePosixPath(path).is_relative_to(_C35_SOURCE) for path in sources
    ):
        return
    if bindings.get("LAYER_4_ENGINE_STUDIO_C14") != "C14":
        raise ValueError("C35 state authority requires realized C14")
    if "C35" in inputs["structure"]["components"]:
        raise ValueError("Competing C214 and legacy C35 state authority")
    fields = parse_component_manifest_fields(carrier.body, tier=1)
    if (fields["component_id"], fields.get("parent", "C31")) != ("C35", "C31"):
        raise ValueError(
            f"C35 state authority has inconsistent identity: {carrier.path}"
        )
    control_name = Path(inputs["control_root"]).name
    _local(root, f"{control_name}/{_C35_NATIVE}", directory=True)
    _local(root, _C35_SOURCE, directory=True)
    boundaries = fields.get("boundaries", {})
    inputs["state_authority"] = {
        "path": _C35_SOURCE,
        "ref": carrier.ref,
        "boundaries": {"state": boundaries["state"]}
        if "state" in boundaries
        else {},
    }
    inputs["evidence"]["state_authority"] = carrier.ref


def _grouping_entry_failures(sources, direct_endpoints):
    failed = False
    for folder, endpoints in direct_endpoints.items():
        directory = PurePosixPath(folder)
        count = sum(
            path.parent == directory
            and path.stem.endswith(("__shared", "__public"))
            for path in map(PurePosixPath, sources)
        )
        if count != 1:
            print(
                f"Expected one __shared or __public entry in {folder}, found {count}; "
                f"direct C214 endpoints: {', '.join(endpoints)}",
                file=sys.stderr,
            )
            failed = True
    return failed


def _capture(root, config):
    from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.IWE_CONSOLE_C43.APP_IWE_CONSOLE.FEATURE_IMPORT_GRAPH_C61.RESOLUTION.code_access_occurrences import (
        code_access_occurrences,
    )
    from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.IWE_CONSOLE_C43.APP_IWE_CONSOLE.FEATURE_IMPORT_GRAPH_C61.SOURCE_CAPTURE.SOURCE_CAPTURE__shared import (
        capture,
    )

    sources = capture(root, None, tuple(config.get("include", ())))
    packages, occurrences = code_access_occurrences(
        root,
        sources,
        tuple(config["python_roots"]),
        python_image_imports=config.get("python_image_imports"),
    )
    folders = {PurePosixPath(path).parent for path in sources} | packages
    return sources, folders, occurrences


def _realization(root, inputs, folders):
    return {
        "schema": "studio-static-realization/v1",
        "structure_sha256": inputs["evidence"]["structure_sha256"],
        "carrier_inventory_sha256": inputs["evidence"]["carrier_inventory_sha256"],
        "bindings": _resolve_bindings(root, inputs, folders),
        "endpoints": inputs["_endpoints"],
    }


def generate_realization(root, model_path, model_digest, carrier_path):
    inputs = prepare(root, model_path, model_digest, carrier_path)
    _, folders, _ = _capture(root, inputs["config"])
    return _realization(root, inputs, folders)


def _coverage(root, inputs, realization_path, *, check_state=False):
    sources, folders, occurrences = _capture(root, inputs["config"])
    captured = _realization(root, inputs, folders)
    realization_bytes = realization_path.read_bytes()
    if _json(realization_bytes) != captured:
        raise ValueError(
            "Generated Studio realization differs from current Active declarations or source"
        )
    inputs["evidence"]["realization_sha256"] = _sha(realization_bytes)
    direct = _grouping_endpoints(
        inputs["structure"]["components"], captured["bindings"], inputs.pop("_endpoints")
    )
    entry_failed = _grouping_entry_failures(sources, direct)
    if check_state:
        _c35_state_authority(root, inputs, sources, captured["bindings"])
    else:
        inputs.pop("_state_carrier")
    scoped = [
        site
        for site in occurrences
        if PurePosixPath(site.source_path).is_relative_to(STUDIO_PATH)
    ]
    if not any(site.status == "internal" for site in scoped):
        raise ValueError(
            "No internal import resolved in the C200 source capture"
        )
    unresolved = 0
    for site in scoped:
        if (
            site.status not in {"internal", "asset", "external"}
            or site.unit == "*"
        ):
            print(
                f"{site.source_path}:{site.line}:{site.column + 1}: "
                f"incomplete Studio import resolution: {site.written} ({site.status})",
                file=sys.stderr,
            )
            unresolved += 1
    inputs["incomplete"] = entry_failed or bool(unresolved)
    inputs["evidence"].update(
        {
            "scoped_imports": len(scoped),
            "resolved_internal_imports": sum(
                site.status == "internal" for site in scoped
            ),
            "unresolved_imports": unresolved,
        }
    )


def main():
    for line in sys.stdin.buffer:
        try:
            request = _json(line)
            root = Path(request["root"]).resolve(strict=True)
            model, digest, carriers, realization = request["inputs"]
            inputs = prepare(root, Path(model), digest, Path(carriers))
            _coverage(
                root,
                inputs,
                Path(realization),
                check_state=request.get("check_state", False),
            )
            response = {"result": inputs}
        except (
            OSError,
            ValueError,
            RuntimeError,
            TypeError,
            KeyError,
            AttributeError,
        ) as error:
            response = {"error": str(error)}
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
