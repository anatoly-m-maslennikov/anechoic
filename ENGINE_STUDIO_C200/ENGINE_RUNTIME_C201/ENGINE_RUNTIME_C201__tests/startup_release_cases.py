"""Generate the native C201 grant/schema acceptance case, not Project Ready."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import yaml

from ...LIBRARIES.schema_setup.declarations import extract

_SCHEMA = "native-startup-release-cases/v1"
_STUDIO_ATOMS = Path("_anechoic_anechoic/ENGINE_STUDIO_C200")
_RUNTIME_SPEC = _STUDIO_ATOMS / (
    "01_TIER_1_ARCHITECTURE/AN-S-5308-SWE-COMPONENT_DECLARATION--declare-engine-runtime.md"
)
_ENDPOINT_SPEC = _STUDIO_ATOMS / (
    "ENGINE_RUNTIME_C201/_SWE/AN-S-5330-SWE-DECLARED_PACKAGE--start-project.md"
)
_SCHEMA_SPEC = _STUDIO_ATOMS / (
    "PROCESSORS_C204/_SWE/AN-S-5354-SWE-DECLARED_PACKAGE--prepare-schema.md"
)
_FORMAL = _STUDIO_ATOMS / "_SPEC/FORMAL_LEAN/programmatic-endpoints"
_OWNER_CONTRACT = _FORMAL / "OwnedSchemaSettlementChecks.lean"
_TABLE_CONTRACT = _FORMAL / "OwnedSchemaAdmissionChecks.lean"
_OWNER_ADMISSION = _FORMAL / "OwnedSchemaAdmission.lean"
_SIDECAR_CONTRACT = _FORMAL / "C202C209SidecarChecks.lean"

_STARTUP_DDL = {
    "C211": (
        "SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211",
        {
            "anechoic_loader.stg_atoms": "AN-S-5853@1",
            "anechoic_loader.stg_ops_ingestion_issues_atoms": "AN-S-5865@1",
            "anechoic_loader.stg_ops_load_attempts": "AN-S-5855@2",
        },
    ),
    "C217": (
        "PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217",
        {
            "atom_processor.int_parsed_atoms": "AN-S-5880@1",
            "atom_processor.int_parsed_atom_relations": "AN-S-5881@1",
            "atom_processor.ops_parse_atom_issues": "AN-S-5882@1",
            "atom_processor.ops_startup_reprojection": "AN-S-5931@1",
        },
    ),
    "C213": (
        "PROCESSORS_C204/PROJECT_MODEL_C213",
        {
            "canon.mrt_model": "AN-S-5884@1",
            "canon.mrt_resolved_templates": "AN-S-5885@1",
        },
    ),
}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source(root: Path, relative: Path) -> dict[str, str]:
    path = root / relative
    if not path.is_file():
        raise ValueError(f"Active authority is unavailable: {relative}")
    return {"path": relative.as_posix(), "sha256": _digest(path)}


def _header(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    opening, marker, rest = text.partition("---\n")
    header, closing, _ = rest.partition("\n---\n")
    if opening or not marker or not closing:
        raise ValueError(f"Expected authored carrier header: {path}")
    try:
        value = yaml.safe_load(header)
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid authored carrier header: {path}") from error
    match value:
        case {"state": dict()}:
            return value
        case _:
            raise ValueError(f"Expected authored carrier state: {path}")


def _active(path: Path, atom_id: str, version: int) -> None:
    if not path.is_file():
        raise ValueError(
            f"Missing Active authority {atom_id}@{version}: {path}"
        )
    header = _header(path)
    state = header["state"]
    if (
        header.get("atom_id") != atom_id
        or state.get("status") != "active"
        or type(state.get("version")) is not int
        or state["version"] != version
    ):
        raise ValueError(
            f"Expected current Active authority {atom_id}@{version}, found "
            f"{header.get('atom_id')}@{state.get('version')} ({state.get('status')}): {path}"
        )


def _active_authority(root: Path, relative: Path, pin: str) -> dict[str, str]:
    atom_id, version = pin.split("@", 1)
    _active(root / relative, atom_id, int(version))
    return {**_source(root, relative), "pin": pin}


def _binding_authority(root: Path, component: str, pin: str) -> dict[str, str]:
    atom_id, _ = pin.split("@", 1)
    scope = root / _STUDIO_ATOMS / component
    active = []
    for path in sorted(scope.rglob(f"{atom_id}[-@]*.md")):
        header = _header(path)
        if (
            header.get("atom_id") == atom_id
            and header["state"].get("status") == "active"
        ):
            active.append(path)
    if len(active) != 1:
        raise ValueError(f"Expected exactly one Active carrier for {pin}")
    return _active_authority(root, active[0].relative_to(root), pin)


def _owner_roster(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    roster = r'\[("C\d+"(?:,\s*"C\d+")*)\]'
    checked = re.findall(
        rf"^#guard {roster}\.all fun id =>", text, re.MULTILINE
    )
    installed = re.findall(rf"\({roster}\.flatMap requiredObjects\)", text)
    owners = list(_STARTUP_DDL)
    if (
        len(checked) != 1
        or len(installed) != 1
        or re.findall(r'"(C\d+)"', checked[0]) != owners
        or re.findall(r'"(C\d+)"', installed[0]) != owners
    ):
        raise ValueError(
            "The checked Lean schema-owner contract disagrees with the closed roster"
        )
    return owners


def _owner_ddl_authorities(root: Path) -> list[dict[str, str]]:
    """Bind only fixed startup tables, never regular Canon or effective-Model DDL."""
    text = (root / _TABLE_CONTRACT).read_text(encoding="utf-8")
    guards = re.findall(
        r'^#guard \(requiredObjects "(C\d+)"\)\.map \(·\.qualifiedName\) ==\s*'
        r"(\[[^\]]*\])",
        text,
        re.MULTILINE,
    )
    if len(guards) != len(_STARTUP_DDL) or {
        owner: json.loads(names) for owner, names in guards
    } != {owner: list(tables) for owner, (_, tables) in _STARTUP_DDL.items()}:
        raise ValueError(
            "The checked Lean fixed table roster disagrees with the Active DDL pins"
        )
    result = []
    for owner, (component, tables) in _STARTUP_DDL.items():
        for table, pin in tables.items():
            source = _binding_authority(root, component, pin)
            path = root / source["path"]
            if (
                path.parent.name != "_SWE"
                or "-SWE-TABLE_DDL--" not in path.name
                or _header(path).get("context", {}).get("template")
                != "table_ddl"
                or extract(path, owner, {table}) is None
            ):
                raise ValueError(
                    f"Expected Active Table DDL {pin} for {owner} {table}: {path}"
                )
            result.append({**source, "owner": owner, "table": table})
    return result


def _require_clauses(path: Path, *clauses: str) -> None:
    """Refuse revision-preserving drift in the clauses this case relies on."""
    text = " ".join(path.read_text(encoding="utf-8").split())
    for clause in clauses:
        if clause not in text:
            raise ValueError(
                f"Missing native grant/schema authority clause in {path}: {clause}"
            )


def _sidecar_bindings(root: Path, path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(
        r'⟨\.(dbServer|dbAdapter), "([a-z_]+)", "(EP\d+)", "(AN-S-\d+@\d+)"⟩'
    )
    rows = pattern.findall(text)
    if len(rows) != 9 or len(set(rows)) != 9:
        raise ValueError(
            "The checked Lean C202/C209 contract is not exactly nine bindings"
        )
    bindings = []
    for component, name, endpoint_id, pin in rows:
        component_root = root / (
            "ENGINE_STUDIO_C200/DB_SERVER_C202/src/c202"
            if component == "dbServer"
            else "ENGINE_STUDIO_C200/LIBRARIES/DB_ADAPTER_C209"
        )
        candidates = list(component_root.rglob(f"{name}__spec_bind.yaml"))
        if len(candidates) != 1:
            raise ValueError(f"Expected one checked binding carrier for {pin}")
        binding = candidates[0]
        try:
            binding_data = yaml.safe_load(binding.read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            raise ValueError(
                f"Invalid checked binding carrier: {binding}"
            ) from error
        if not isinstance(binding_data, dict) or binding_data.get(
            "implements"
        ) != [pin]:
            raise ValueError(
                f"Expected exact checked binding {pin}: {binding}"
            )
        expected_source = binding.parent / (
            f"{name}__shared.rs"
            if component == "dbServer"
            else f"{name}__shared.py"
        )
        if not expected_source.is_file():
            raise ValueError(
                f"Checked carrier source is unavailable: {expected_source}"
            )
        bindings.append(
            {
                "component": "C202" if component == "dbServer" else "C209",
                "endpoint": name,
                "endpoint_id": endpoint_id,
                "pin": pin,
                "active_authority": _binding_authority(
                    root,
                    "DB_SERVER_C202"
                    if component == "dbServer"
                    else "DB_ADAPTER_C209",
                    pin,
                ),
                "binding_path": str(binding.relative_to(root)),
                "binding_sha256": _digest(binding),
                "source_path": str(expected_source.relative_to(root)),
                "source_sha256": _digest(expected_source),
            }
        )
    return bindings


def generate(root: Path) -> dict:
    """Return the only native release case supported by checked Active authority."""
    root = root.resolve(strict=True)
    active = [
        _active_authority(root, _RUNTIME_SPEC, "AN-S-5308@14"),
        _active_authority(root, _ENDPOINT_SPEC, "AN-S-5330@6"),
        _active_authority(root, _SCHEMA_SPEC, "AN-S-5354@5"),
    ]
    _require_clauses(
        root / _RUNTIME_SPEC,
        'c201_database_operations (.ok false) "/a" = .ok [.createAt "/a/.anechoic_runtime/project.duckdb", .openAt "/a/.anechoic_runtime/project.duckdb"]',
        "The fresh branch uses the existing component-owned schema and shipped Canonical Model/Template installation",
        "the retained branch verifies the existing schema, shipped Canonical basis and projection without repair or a fresh install",
        "Setup does not transfer writer authority.",
    )
    _require_clauses(
        root / _ENDPOINT_SPEC,
        "The ordinary EP38 return settles the one atomic foreground load for this Project, not registration alone.",
    )
    _require_clauses(
        root / _SCHEMA_SPEC,
        "A schema request identifies one owner, the exact installed catalog basis, the issued owner-scoped writer and the selected Project database",
        "C211 and C217 retain their fixed startup tables",
        "Install that fixed table only in fresh C217 setup. Retained startup checks its exact definition; it never creates, repairs or migrates it.",
        "Shipping declarations neither changes the bootstrap roster nor authorizes installation under the bootstrap writer",
        "Anechoic.SchemaInstallation.Owned.prepareFor mode database trusted installed commit trace request",
    )
    owners = _owner_roster(root / _OWNER_CONTRACT)
    ddl = _owner_ddl_authorities(root)
    bindings = _sidecar_bindings(root, root / _SIDECAR_CONTRACT)
    provision = [
        (row["component"], row["endpoint"], row["endpoint_id"], row["pin"])
        for row in bindings
        if row["endpoint"] in {"provision_database", "create_database"}
    ]
    if provision != [
        ("C202", "create_database", "EP1", "AN-S-5339@2"),
        ("C209", "provision_database", "EP5", "AN-S-5346@2"),
    ]:
        raise ValueError(
            "The checked sidecar bindings disagree with the native provision pins"
        )
    return {
        "schema": _SCHEMA,
        "cases": [
            {
                "case_id": "c201-issued-native-startup-grants",
                "command_module": (
                    "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201."
                    "ENGINE_RUNTIME_C201__tests.native_startup_grants"
                ),
                "command_path": (
                    "ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/"
                    "ENGINE_RUNTIME_C201__tests/native_startup_grants.py"
                ),
                "required_artifacts": ["c202_binary", "studio_atoms"],
                "authorities": [
                    *active,
                    _source(root, _OWNER_CONTRACT),
                    _source(root, _OWNER_ADMISSION),
                    _source(root, _TABLE_CONTRACT),
                    _source(root, _SIDECAR_CONTRACT),
                    *ddl,
                ],
                "owner_roster": owners,
                "bindings": bindings,
            }
        ],
    }


def write_generated_case(root: Path, output: Path) -> None:
    output = output.resolve(strict=False)
    if output.exists():
        raise ValueError(f"Generated case artifact already exists: {output}")
    plan = generate(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(plan, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        write_generated_case(arguments.project_root, arguments.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
