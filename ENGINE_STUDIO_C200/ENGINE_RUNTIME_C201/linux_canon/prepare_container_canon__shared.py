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
from time import monotonic_ns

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
    "5931",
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
    roots = tuple(
        studio_formal / name
        for name in ("programmatic-endpoints", "programmatic-spec")
    )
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
            else tuple(base / relative.with_suffix(".lean") for base in roots)
        )
        available = [path for path in candidates if path.is_file()]
        if not available:
            return
        (path,) = available
        visiting.add(name)
        for imported in IMPORT.findall(path.read_text(encoding="utf-8")):
            visit(imported)
        root = (
            generated.parent
            if path == generated
            else next(base for base in roots if path.is_relative_to(base))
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
            "source": (
                path.relative_to(studio_formal).as_posix()
                if root.is_relative_to(studio_formal)
                else f"generated/{path.name}"
            ),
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
        raise ValueError(
            "Formal source bytes changed while compiling Linux C217"
        )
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
    raw_publication = any(
        is_active_schema_atom(path, studio)
        and '"atom_processor.ops_publication_commits"'
        in path.read_text(encoding="utf-8")
        for path in studio.rglob("AN-S-5931-SWE-TABLE_DDL--*.md")
    )
    for number in (*SCHEMA_ATOMS, "5935") if raw_publication else SCHEMA_ATOMS:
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


def verify_architecture_import_package(
    package,
    *,
    revision,
    model_digest,
    carrier_pins_digest,
    lean_version,
    platform,
):
    """Verify a separately exported post-Static Architecture import package."""
    pins = _verified_architecture_import_pins(
        package,
        revision=revision,
        model_digest=model_digest,
        carrier_pins_digest=carrier_pins_digest,
        lean_version=lean_version,
        platform=platform,
    )
    return pins["receipt.json"]


def _verified_architecture_import_pins(
    package,
    *,
    revision,
    model_digest,
    carrier_pins_digest,
    lean_version,
    platform,
):
    receipt_path = package / "receipt.json"
    try:
        raw = receipt_path.read_bytes()
        receipt = json.loads(raw)
    except (OSError, ValueError) as error:
        raise ValueError(
            "Missing or malformed Architecture import receipt"
        ) from error
    expected = {
        "schema": "studio-architecture-imports-v1",
        "source_revision": revision,
        "model_sha256": model_digest,
        "carrier_pins_sha256": carrier_pins_digest,
        "lean_version": lean_version,
        "platform": list(platform),
    }
    if (
        not isinstance(receipt, dict)
        or {k: v for k, v in receipt.items() if k != "modules"} != expected
    ):
        raise ValueError(
            "Architecture import receipt is not for the exact candidate basis"
        )
    modules = receipt.get("modules")
    if not isinstance(modules, dict) or "LocalSolution.olean" not in modules:
        raise ValueError(
            "Architecture import receipt is missing its checked seed"
        )
    actual = {
        p.relative_to(package).as_posix()
        for p in package.rglob("*")
        if p.is_file()
    }
    if actual != {"receipt.json", *modules}:
        raise ValueError(
            "Architecture import package differs from its exact receipt inventory"
        )
    for relative, digest in modules.items():
        path = package / relative
        if (
            not isinstance(digest, str)
            or path.is_symlink()
            or hash_file(path) != digest
        ):
            raise ValueError(
                f"Architecture import does not match its receipt: {relative}"
            )
    receipt_digest = hashlib.sha256(raw).hexdigest()
    if receipt_path.is_symlink() or hash_file(receipt_path) != receipt_digest:
        raise ValueError(
            "Architecture import receipt changed during admission"
        )
    return {**modules, "receipt.json": receipt_digest}


def verify_candidate_architecture_imports(
    context,
    inventory,
    *,
    revision,
    model_digest,
    carrier_pins_digest,
    lean_version,
):
    """Bind the verified Linux ARM64 imports to the already-read SHA256SUMS.

    The caller supplies the frozen revision and Model SHA, the SHA of the exact
    Static carrier pin bytes, and an independently checked Linux Lean version.
    Return the admitted Architecture receipt's SHA-256 hex digest.
    """
    pins = _verified_architecture_import_pins(
        context / "architecture-imports",
        revision=revision,
        model_digest=model_digest,
        carrier_pins_digest=carrier_pins_digest,
        lean_version=lean_version,
        platform=("linux", "aarch64"),
    )
    expected = [
        f"{digest}  architecture-imports/{relative}".encode()
        for relative, digest in pins.items()
    ]
    scope = re.compile(rb"^\s*\S+[ \t]+\*?(?:\./)*architecture-imports(?:/|$)")
    reported = [row for row in inventory.splitlines() if scope.match(row)]
    if sorted(reported) != sorted(expected):
        raise ValueError(
            "Linux checksum inventory does not exactly bind architecture-imports"
        )
    return pins["receipt.json"]


def verify_staged_projection_artifacts(context, reported):
    from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (
        RECEIPT,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.projection_artifacts.projection_layout__shared import (
        RAW_PROGRAM_FILENAME,
        require_projection_program,
        require_raw_publication_program,
    )

    package = context / "model-package"
    receipt = package / RECEIPT
    receipt_digest = require_inventory_entry(reported, context, receipt)
    raw = receipt.read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_digest:
        raise ValueError(
            "Linux Model build receipt changed during verification"
        )
    try:
        lean_version = json.loads(raw)["lean_version"]
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("Invalid packaged C213 Lean version") from error
    if not isinstance(lean_version, str) or not lean_version:
        raise ValueError("Invalid packaged C213 Lean version")
    artifact = context / "projection-layout.json"
    digest = require_inventory_entry(reported, context, artifact)
    layout_raw = artifact.read_bytes()
    program = context / "projection-program.json"
    program_digest = require_inventory_entry(reported, context, program)
    require_projection_program(
        program.read_bytes(),
        program_digest,
        layout_raw,
        digest,
        context / "model.json",
        package,
        lean_version,
    )
    raw_program = context / RAW_PROGRAM_FILENAME
    raw_digest = require_inventory_entry(reported, context, raw_program)
    require_raw_publication_program(
        raw_program.read_bytes(),
        raw_digest,
        layout_raw,
        digest,
        context / "model.json",
        package,
        lean_version,
    )
    return lean_version


def verify_staged_schema(studio, context):
    """Bind the existing packaged DDL roster to the candidate's Active carriers."""
    inventory = (context / "SHA256SUMS").read_bytes()
    reported = inventory.decode("utf-8").splitlines()
    shipped = context / "atoms"
    sources = dict(schema_sources(studio))
    unexpected = {
        path.relative_to(shipped) for path in shipped.rglob("*.md")
    } - sources.keys()
    if unexpected:
        raise ValueError(f"Unexpected packaged DDL carrier: {min(unexpected)}")
    for relative, source in sources.items():
        carried = shipped / relative
        if carried.is_symlink() or not carried.is_file():
            raise ValueError(
                f"Missing regular packaged DDL carrier: {relative}"
            )
        if carried.read_bytes() != source.read_bytes():
            raise ValueError(
                f"Packaged DDL carrier differs from frozen Active Spec: {relative}"
            )
        require_inventory_entry(reported, context, carried)
    return hashlib.sha256(inventory).hexdigest()


def rule_source_pins(baseline):
    return [
        {
            "source": path.relative_to(baseline).as_posix(),
            "sha256": hash_file(path),
        }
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
        run(
            sys.executable,
            "-B",
            formal / "policy-library/verify.py",
            lean,
            "--sources-only",
            "--report-dir",
            sources,
        )
        pins = rule_source_pins(sources / "runs/baseline")
    if not pins or receipt.read_bytes() != encode_formal_pins(pins):
        raise ValueError(
            "Linux rule sources differ from the frozen Active baseline"
        )
    compiled = {path.relative_to(rules) for path in rules.rglob("*.olean")}
    expected = {Path(pin["source"]).with_suffix(".olean") for pin in pins}
    if compiled != expected:
        raise ValueError(
            "Linux compiled rule inventory differs from the Active baseline"
        )
    for path in sorted(expected):
        require_inventory_entry(reported, context, rules / path)


def verify_canon_context(
    studio, context, lean, *, revision, model_digest, carrier_pins_digest
):
    """Verify the Linux Canon context and its sealed Architecture imports."""
    inventory_digest = verify_staged_schema(studio, context)
    inventory = (context / "SHA256SUMS").read_bytes()
    if hashlib.sha256(inventory).hexdigest() != inventory_digest:
        raise ValueError(
            "Linux Canon checksum inventory changed during verification"
        )
    reported = inventory.decode("utf-8").splitlines()
    linux_lean_version = verify_staged_projection_artifacts(context, reported)
    verify_candidate_architecture_imports(
        context,
        inventory,
        revision=revision,
        model_digest=model_digest,
        carrier_pins_digest=carrier_pins_digest,
        lean_version=linux_lean_version,
    )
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
        raise ValueError(
            "Linux C217 Formal sources differ from the frozen candidate"
        )
    for relative, _, _ in sources:
        require_inventory_entry(
            reported, context, output / relative.with_suffix(".olean")
        )
    return inventory_digest


def _phase_start():
    """Sample the clock without making timing a stage prerequisite."""
    try:
        return monotonic_ns()
    except OSError, RuntimeError:
        return None


def _record_phase(phase, started):
    """Write an unbuffered timing line without changing stage settlement."""
    if started is None:
        return
    try:
        elapsed_ms = (monotonic_ns() - started) // 1_000_000
        if elapsed_ms >= 0:
            os.write(
                sys.stderr.fileno(),
                f"phase={phase} elapsed_ms={elapsed_ms}\n".encode("ascii"),
            )
    except AttributeError, OSError, RuntimeError, ValueError:
        return


def prepare(
    repo, lean_root, output, work, *, verified_model=None, architecture=None
):
    lean = lean_root / "bin/lean"
    modules = ()
    if architecture is None:
        run(lean, "--version")
    else:
        from ._linux_architecture import CheckedArchitectureSources

        architecture = CheckedArchitectureSources.model_validate(architecture)
        modules = architecture.require()
        staged = architecture.evidence / "linux-prerequisites/lean.version"
        if subprocess.check_output([lean, "--version"]) != staged.read_bytes():
            raise ValueError("Linux Lean differs from the staged prerequisite")
    studio = repo / "_anechoic_anechoic" / STUDIO
    formal = studio / "_SPEC/FORMAL_LEAN"
    work.mkdir()
    output.mkdir()
    started = _phase_start()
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
    if (
        architecture is not None
        and hash_file(model) != architecture.model_digest
    ):
        raise ValueError(
            "Linux Model differs from the Model checked by Static"
        )
    _record_phase("model", started)
    started = _phase_start()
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
    baseline = rule_logs / "runs/baseline"
    stage_rule_package(baseline, rules)
    _record_phase("rules", started)
    if architecture is not None:
        from ._linux_architecture import compile_and_seal

        started = _phase_start()
        compile_and_seal(
            architecture,
            modules,
            repo,
            lean,
            baseline,
            model_package,
            work / "architecture-closure",
            output / "architecture-imports",
        )
        _record_phase("architecture", started)
    started = _phase_start()
    build_formal(
        formal,
        studio,
        lean,
        rules,
        model_package,
        output / "formal-package",
        work,
    )
    _record_phase("formal", started)
    started = _phase_start()
    run(
        sys.executable,
        "-B",
        "-m",
        "ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.build_projection_layout",
        repo,
        lean,
        output,
        cwd=repo,
    )
    _record_phase("projection", started)
    started = _phase_start()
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
    _record_phase("final-staging", started)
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
