"""Build the named studio_canon Docker context with Linux Lean inside OrbStack."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

STUDIO = Path("ENGINE_STUDIO_C200")
BLUEPRINT = Path(
    "_anechoic_anechoic/LAYER_1_ONTOLOGY_BLUEPRINT_C82/LAYER_1_ONTOLOGY_BLUEPRINT_C222/_SPEC/FORMAL_LEAN"
)
IMPORT = re.compile(r"^(?:(?:public|meta)\s+)*import\s+(\S+)", re.MULTILINE)
SCHEMA_ATOMS = (
    "5853",
    "5855",
    "5865",
    "5880",
    "5881",
    "5882",
    "5884",
    "5885",
    "5886",
    "5887",
    "5888",
    "5889",
    "5905",
    "5906",
    "5907",
    "5908",
    "5909",
    "5910",
    "5911",
    "5912",
    "5913",
)
NON_ACTIVE_FOLDERS = {"01_draft", "02_ready", "09_archived"}
STATUS = re.compile(r"^  status: ([a-z_]+)$", re.MULTILINE | re.IGNORECASE)


def run(*argv, **options):
    env = dict(options.pop("env", os.environ))
    env.pop("ANECHOIC_STUDIO_INCLUDE_DRAFTS", None)
    subprocess.run(argv, check=True, env=env, **options)


def generate_formal_ddl(studio_formal, studio_atoms, work):
    generated = work / "CurrentFormalHashesDDL.lean"
    with generated.open("w", encoding="utf-8") as stream:
        run(
            sys.executable,
            "-B",
            studio_formal / "programmatic-endpoints/stage_one_ddl.py",
            studio_atoms,
            "--hash-view",
            stdout=stream,
        )
    return generated


def formal_sources(studio_formal, generated):
    roots = tuple(studio_formal / name for name in ("programmatic-endpoints", "programmatic-spec"))
    ordered = []
    done = set()
    visiting = set()

    def visit(name):
        if name in done:
            return
        if name in visiting:
            raise ValueError(f"Circular formal import: {name}")
        relative = Path(*name.split("."))
        candidates = (
            (generated,)
            if name == "CurrentFormalHashesDDL"
            else tuple(
                base / relative.with_suffix(".lean")
                for base in roots
            )
        )
        available = [path for path in candidates if path.is_file()]
        if not available:
            return
        (path,) = available
        visiting.add(name)
        for imported in IMPORT.findall(path.read_text(encoding="utf-8")):
            visit(imported)
        root = generated.parent if path == generated else next(
            base for base in roots if path.is_relative_to(base)
        )
        ordered.append((relative, path, root))
        visiting.remove(name)
        done.add(name)

    visit("AtomProjectionScoped")
    if "AtomProjectionScoped" not in done:
        raise ValueError("Missing AtomProjectionScoped Formal source")
    return ordered


def formal_source_pins(studio_formal, sources):
    return [
        {
            "module": relative.as_posix(),
            "source": (path.relative_to(studio_formal).as_posix()
                       if root.is_relative_to(studio_formal) else f"generated/{path.name}"),
            "sha256": hash_file(path),
        }
        for relative, path, root in sources
    ]


def encode_formal_pins(pins):
    return (json.dumps(pins, sort_keys=True) + "\n").encode("utf-8")


def build_formal(studio_formal, studio_atoms, lean, rules, model, out, work):
    generated = generate_formal_ddl(studio_formal, studio_atoms, work)
    sources = formal_sources(studio_formal, generated)
    pins = formal_source_pins(studio_formal, sources)
    out.mkdir()
    env = {
        **os.environ,
        "LEAN_PATH": os.pathsep.join(map(str, (out, rules, model))),
        "LEAN_ABORT_ON_PANIC": "1",
    }
    for relative, path, root in sources:
        target = out / relative.with_suffix(".olean")
        target.parent.mkdir(parents=True, exist_ok=True)
        run(
            lean,
            f"--root={root}",
            "-DwarningAsError=true",
            "-o",
            target,
            path,
            env=env,
        )
    if formal_source_pins(studio_formal, sources) != pins:
        raise ValueError("Formal source bytes changed while compiling Linux C217")
    (out / "source-pins.json").write_bytes(encode_formal_pins(pins))
    print(f"PASS built {len(sources)} Linux C217 formal modules", flush=True)


def hash_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def is_active_schema_atom(path, studio):
    if (
        NON_ACTIVE_FOLDERS.intersection(path.relative_to(studio).parts[:-1])
        or path.is_symlink()
    ):
        return False
    front, delimiter, _ = path.read_text(encoding="utf-8").partition("\n---\n")
    return bool(
        delimiter
        and front.startswith("---\n")
        and STATUS.findall(front) == ["active"]
    )


def schema_sources(studio):
    for number in SCHEMA_ATOMS:
        candidates = [
            path
            for path in studio.rglob(f"AN-S-{number}-SWE-TABLE_DDL--*.md")
            if is_active_schema_atom(path, studio)
        ]
        if len(candidates) != 1:
            raise ValueError(
                f"Expected one Active table declaration AN-S-{number}, found {len(candidates)}"
            )
        (path,) = candidates
        yield path.relative_to(studio), path


def stage_schema(studio, destination):
    for relative, path in schema_sources(studio):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def require_inventory_entry(reported, context, path):
    relative = path.relative_to(context).as_posix()
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular packaged input: {relative}")
    digest = hash_file(path)
    if reported.count(f"{digest}  {relative}") != 1:
        raise ValueError(f"Linux checksum inventory does not bind {relative}")
    return digest


def verify_staged_projection_layout(context, reported):
    from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (
        RECEIPT,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.projection_layout__shared import (
        require_projection_layout,
    )

    package = context / "model-package"
    receipt = package / RECEIPT
    receipt_digest = require_inventory_entry(reported, context, receipt)
    raw = receipt.read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_digest:
        raise ValueError("Linux Model build receipt changed during verification")
    try:
        lean_version = json.loads(raw)["lean_version"]
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("Invalid packaged C213 Lean version") from error
    if not isinstance(lean_version, str) or not lean_version:
        raise ValueError("Invalid packaged C213 Lean version")
    artifact = context / "projection-layout.json"
    digest = require_inventory_entry(reported, context, artifact)
    return require_projection_layout(
        artifact.read_bytes(), digest, context / "model.json", package,
        lean_version, project_config=True,
    )


def verify_staged_schema(studio, context):
    """Bind the existing packaged DDL roster to the candidate's Active carriers."""
    inventory = (context / "SHA256SUMS").read_bytes()
    reported = inventory.decode("utf-8").splitlines()
    shipped = context / "atoms"
    sources = dict(schema_sources(studio))
    unexpected = {path.relative_to(shipped) for path in shipped.rglob("*.md")} - sources.keys()
    if unexpected:
        raise ValueError(f"Unexpected packaged DDL carrier: {min(unexpected)}")
    for relative, source in sources.items():
        carried = shipped / relative
        if carried.is_symlink() or not carried.is_file():
            raise ValueError(f"Missing regular packaged DDL carrier: {relative}")
        if carried.read_bytes() != source.read_bytes():
            raise ValueError(f"Packaged DDL carrier differs from frozen Active Spec: {relative}")
        require_inventory_entry(reported, context, carried)
    return hashlib.sha256(inventory).hexdigest()


def rule_source_pins(baseline):
    return [
        {"source": path.relative_to(baseline).as_posix(), "sha256": hash_file(path)}
        for path in sorted(baseline.rglob("*.lean"))
    ]


def stage_rule_package(baseline, rules):
    pins = rule_source_pins(baseline)
    if not pins:
        raise ValueError("Missing materialized Studio rule sources")
    for pin in pins:
        module = Path(pin["source"]).with_suffix(".olean")
        target = rules / module
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(baseline / module, target)
    (rules / "source-pins.json").write_bytes(encode_formal_pins(pins))


def verify_rule_package(formal, context, reported, lean):
    rules = context / "rule-package"
    receipt = rules / "source-pins.json"
    require_inventory_entry(reported, context, receipt)
    with TemporaryDirectory(prefix="studio-rule-basis-") as temporary:
        sources = Path(temporary) / "rules"
        run(sys.executable, "-B", formal / "policy-library/verify.py", lean,
            "--sources-only", "--report-dir", sources)
        pins = rule_source_pins(sources / "runs/baseline")
    if not pins or receipt.read_bytes() != encode_formal_pins(pins):
        raise ValueError("Linux rule sources differ from the frozen Active baseline")
    compiled = {path.relative_to(rules) for path in rules.rglob("*.olean")}
    expected = {Path(pin["source"]).with_suffix(".olean") for pin in pins}
    if compiled != expected:
        raise ValueError("Linux compiled rule inventory differs from the Active baseline")
    for path in sorted(expected):
        require_inventory_entry(reported, context, rules / path)


def verify_canon_context(studio, context, lean):
    """Verify frozen DDL, rule and C217 sources for the Linux context."""
    inventory_digest = verify_staged_schema(studio, context)
    inventory = (context / "SHA256SUMS").read_bytes()
    if hashlib.sha256(inventory).hexdigest() != inventory_digest:
        raise ValueError("Linux Canon checksum inventory changed during verification")
    reported = inventory.decode("utf-8").splitlines()
    verify_staged_projection_layout(context, reported)
    formal = studio / "_SPEC/FORMAL_LEAN"
    verify_rule_package(formal, context, reported, lean)
    output = context / "formal-package"
    receipt = output / "source-pins.json"
    require_inventory_entry(reported, context, receipt)
    with TemporaryDirectory(prefix="studio-formal-basis-") as temporary:
        generated = generate_formal_ddl(formal, studio, Path(temporary))
        sources = formal_sources(formal, generated)
        expected = formal_source_pins(formal, sources)
    if receipt.read_bytes() != encode_formal_pins(expected):
        raise ValueError("Linux C217 Formal sources differ from the frozen candidate")
    for relative, _, _ in sources:
        require_inventory_entry(reported, context, output / relative.with_suffix(".olean"))
    return inventory_digest


def prepare(repo, lean_root, output, work, *, verified_model=None):
    lean = lean_root / "bin/lean"
    run(lean, "--version")
    studio = repo / "_anechoic_anechoic" / STUDIO
    formal = studio / "_SPEC/FORMAL_LEAN"
    work.mkdir()
    output.mkdir()
    model, model_package = output / "model.json", output / "model-package"
    if verified_model is None:
        run(
            sys.executable,
            "-B",
            "-m",
            "ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.verify",
            lean,
            model,
            "--blueprint",
            repo / BLUEPRINT,
            "--package-dir",
            model_package,
            "--compile-only",
            cwd=repo,
        )
    else:
        shutil.copy2(
            verified_model / "model.json", model, follow_symlinks=False
        )
        shutil.copytree(
            verified_model / "model-package", model_package, symlinks=True
        )
        if (
            model.is_symlink()
            or (model_package / "effective_project_model.olean").exists()
        ):
            raise ValueError("Expected a regular Canonical Model export")
        run(
            sys.executable,
            "-B",
            "-c",
            "import subprocess, sys; from pathlib import Path; "
            "from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared "
            "import require_model_build; "
            "model, package, lean = map(Path, sys.argv[1:]); "
            'print(require_model_build(model, package, subprocess.check_output([lean, "--version"], text=True).strip()))',
            model,
            model_package,
            lean,
            cwd=repo,
        )
    rule_logs = work / "rules"
    run(
        sys.executable,
        "-B",
        formal / "policy-library/verify.py",
        lean,
        "--report-dir",
        rule_logs,
    )
    rules = output / "rule-package"
    stage_rule_package(rule_logs / "runs/baseline", rules)
    build_formal(
        formal,
        studio,
        lean,
        rules,
        model_package,
        output / "formal-package",
        work,
    )
    run(
        sys.executable, "-B", "-m",
        "ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.build_projection_layout",
        repo, lean, output, cwd=repo,
    )
    stage_schema(studio, output / "atoms")
    shutil.copytree(
        lean_root,
        output / "lean",
        symlinks=True,
        ignore=shutil.ignore_patterns(".DS_Store"),
    )
    inventory = [
        f"{hash_file(path)}  {path.relative_to(output)}"
        for path in sorted(output.rglob("*"))
        if path.is_file() and path.name != ".DS_Store"
    ]
    (output / "SHA256SUMS").write_text(
        "\n".join(inventory) + "\n", encoding="utf-8"
    )
    print(f"PASS prepared context: {len(inventory)} hashed files", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("repo", "lean_root", "output", "work"):
        parser.add_argument(argument, type=Path)
    parser.add_argument(
        "--verified-model",
        type=Path,
        help="Reuse an existing Linux C213 export with an exact matching receipt",
    )
    args = parser.parse_args()
    prepare(
        args.repo.resolve(strict=True),
        args.lean_root.resolve(strict=True),
        args.output.resolve(),
        args.work.resolve(),
        verified_model=args.verified_model.resolve(strict=True)
        if args.verified_model
        else None,
    )
