#!/usr/bin/env python3
"""Run the scoped Active Formal compile/export review after Static and parser cap.

This is not the release Spec gate. It does not run effect cases or other
verifier executables, update carriers, or reuse locally compiled modules.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[4]
STUDIO = Path("_anechoic_anechoic/ENGINE_STUDIO_C200")
EXPORTER = "export_stage1_effect_cases.sh"
# The unchanged exporter's compiled package interface, not a module inventory.
COVERAGE = "ReleaseToolCoverage"
EXPORT_INPUTS = ("ActiveEndpointSources", COVERAGE, "ReleaseEffectTrace")
WARNINGS = "-DwarningAsError=true"
LEAN_PIN = re.compile(
    r"Lean \(version 4\.31\.0, [^,]+, commit 68218e876d2a38b1985b8590fff244a83c321783, Release\)"
)
MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_']*(?:\.[A-Za-z_][A-Za-z0-9_']*)*")
DIGEST = re.compile(r"[0-9a-f]{64}")
INACTIVE = {"01_draft", "02_ready", "09_archived"}
C213_SOURCE_PINS = "canonical-source-pins.json"
SCHEMA = "studio-formal-source-plan/v1"
VERIFIER_ROOT = "$SCRATCH"
POLICY_ROOT = "$SCRATCH/contract-check/runs/baseline"


class ReviewError(ValueError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def direct_file(path: Path, label: str) -> Path:
    if not path.is_file() or path.resolve() != path:
        raise ReviewError(f"{label} is not a direct file: {path}")
    return path


def pinned_bytes(path: Path, expected: str, label: str) -> bytes:
    data = direct_file(path, label).read_bytes()
    if digest(data) != expected:
        raise ReviewError(f"{label} digest changed since the source plan: {path}")
    return data


def module_path(module: str, suffix: str) -> Path:
    if not MODULE.fullmatch(module):
        raise ReviewError(f"Invalid planned Lean module: {module!r}")
    return Path(*module.split(".")).with_suffix(suffix)


@dataclass(frozen=True)
class Job:
    index: int
    label: str
    source: Path
    lean_leaf: Path
    sha256: str
    imports: tuple[int, ...]
    source_imports: tuple[tuple[str, int], ...]
    external_imports: tuple[tuple[str, str], ...]
    output_root: str | None
    search: tuple[str, ...]
    phase: str
    module: str | None
    proof: bool
    active_root: bool
    checkout_source: Path | None
    unresolved: bool
    origin: str


@dataclass(frozen=True)
class Plan:
    jobs: tuple[Job, ...]
    sha256: str
    exporter_sha256: str
    carrier_pins: Path
    carrier_sha256: str
    c213_source_sha256: str
    source_plan: Path
    exporter_index: int
    parser_cap: dict
    deferred_parser_inputs: frozenset[str]


def choose_roots(plan: Plan, names: list[str]) -> set[int]:
    if not names or len(names) != len(set(names)):
        raise ReviewError("Select distinct Active targets using --root")
    selected = set()
    for name in names:
        candidates = [job for job in plan.jobs if job.active_root and
                      (job.module == name or (job.proof and job.source.stem == name))]
        # A named module can also have a pass over the exact same source without
        # -o. Select the producer; its elaboration checks the same statements.
        producers = [job for job in candidates if job.module is not None]
        candidates = producers or candidates
        if len(candidates) != 1:
            reason = "is ambiguous" if candidates else "has no local Active producer or check"
            raise ReviewError(f"Root {name!r} {reason} in the source plan")
        selected.add(candidates[0].index)
    return selected


def export_jobs(plan: Plan) -> tuple[Job, ...]:
    selected = []
    for name in EXPORT_INPUTS:
        candidates = [job for job in plan.jobs if job.module == name and
                      job.output_root == VERIFIER_ROOT and job.index < plan.exporter_index]
        if not candidates:
            raise ReviewError(f"Named Stage 1 exporter is missing local verifier producer {name}")
        selected.append(candidates[-1])
    return tuple(selected)


def select(plan: Plan, names: list[str]) -> tuple[Job, ...]:
    """Follow verifier producer identities; do not merge policy/verifier names."""
    roots = choose_roots(plan, names)
    affected = set(roots)
    needed = roots | {job.index for job in export_jobs(plan)}
    for job in plan.jobs:
        if affected.isdisjoint(job.imports):
            continue
        if job.module is not None:
            affected.add(job.index)
        if job.proof:
            needed.add(job.index)
    for job in reversed(plan.jobs):
        if job.index in needed:
            needed.update(job.imports)
    selected = tuple(job for job in plan.jobs if job.index in needed)
    outputs = set()
    for job in selected:
        if job.unresolved:
            raise ReviewError(f"{job.label}: source plan could not resolve this step completely")
        if job.module is not None:
            key = (job.output_root, job.module)
            if key in outputs:
                raise ReviewError(f"{job.label}: selected producers would overwrite {job.module} in {job.output_root}")
            outputs.add(key)
    return selected


def require_digest(value: object, label: str) -> str:
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise ReviewError(f"Invalid source-plan SHA-256 for {label}")
    return value


def relative(value: object, label: str) -> Path:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ReviewError(f"Invalid {label}: {value!r}")
    path = Path(value)
    if path.is_absolute() or not path.parts or ".." in path.parts or path.as_posix() != value:
        raise ReviewError(f"Invalid {label}: {value!r}")
    return path


def planned_search(row: dict) -> tuple[str, ...]:
    search = tuple(row["search"])
    phase = row["phase"]
    valid = {"bootstrap": {(VERIFIER_ROOT,)}, "policy": {(POLICY_ROOT,)},
             "verifier": {(VERIFIER_ROOT,), (VERIFIER_ROOT, POLICY_ROOT)}}
    if search not in valid.get(phase, set()):
        raise ReviewError(f"Step {row['index']}: foreign or unordered Lean search roots {search!r}")
    output = row["output_root"]
    expected = search[0] if row["kind"] == "compile" else None
    if output != expected:
        raise ReviewError(f"Step {row['index']}: foreign Lean output root {output!r}")
    return search


def planned_imports(row: dict, producers: dict, search: tuple[str, ...]) -> tuple[tuple[int, ...], tuple[tuple[str, str], ...]]:
    from formal_source_plan import STDLIB

    index = row["index"]
    local, external = [], []
    for edge in row["imports"]:
        target, resolution, producer = edge["module"], edge["resolution"], edge["producer"]
        module_path(target, ".lean")
        prior = [p for root in search for p in reversed(producers.get((root, target), ()))
                 if p["index"] < index and not (p["phase"] == row["phase"] == "bootstrap")]
        if resolution == "producer" and type(producer) is int and prior and prior[0]["index"] == producer:
            local.append(producer)
        elif producer is None and not prior and (resolution == "unknown" or
                 (resolution == "stdlib" and target in STDLIB) or
                 (resolution == "c213" and row["phase"] != "policy")):
            external.append((target, resolution))
        else:
            raise ReviewError(f"Step {index} ({row['origin']}): invalid declared resolution for {target} ({resolution}, producer {producer})")
    return tuple(local), tuple(external)


def planned_lean_leaf(row: dict, origin_type: str, original: Path) -> Path:
    """Preserve the module name Lean derives from the declared --root and input."""
    cwd = row["cwd"]

    def normalized(value: str) -> Path:
        return Path(posixpath.normpath(value if value.startswith("$") else f"{cwd}/{value}"))

    args = iter(row["argv"])
    root, source, output = Path(cwd), None, None
    for arg in args:
        if arg.startswith("--root="):
            root = normalized(arg.removeprefix("--root="))
        elif arg == "-o":
            output = normalized(next(args, ""))
        elif arg not in {WARNINGS, "--run"}:
            source = normalized(arg)
            break
    expected = Path("$REPO" if origin_type == "repo" else "$SCRATCH") / original
    if source != expected:
        raise ReviewError(f"Step {row['index']}: Lean invocation does not identify its emitted source")
    if row["kind"] == "run":
        return Path(original.name)  # Not replayed by this review; --run need not be rooted in cwd.
    if not expected.is_relative_to(root) or not root.parts or root.parts[0] not in {"$REPO", "$SCRATCH"}:
        raise ReviewError(f"Step {row['index']}: Lean invocation has a foreign source root")
    if row["kind"] == "compile":
        expected_output = Path(row["output_root"]) / module_path(row["module"], ".olean")
        if output != expected_output:
            raise ReviewError(f"Step {row['index']}: Lean invocation has a foreign output path")
    return expected.relative_to(root)


def read_job(row: dict, producers: dict, unknown: set[int], repo: Path, directory: Path) -> Job | None:
    index, kind, origin = row["index"], row["kind"], row["origin"]
    if kind not in {"compile", "check", "run"} or not isinstance(origin, str):
        raise ReviewError(f"Invalid source-plan step {index}")
    origin_type, _, name = origin.partition(":")
    original = relative(name, f"origin of step {index}")
    if origin_type not in {"repo", "generated"} or original.suffix != ".lean":
        raise ReviewError(f"Invalid source-plan origin at step {index}: {origin!r}")
    if row["source"] is None:
        if kind == "check" and row.get("deferred_emitter") and index in unknown:
            return None  # No supplied source; not a usable compile/check step.
        raise ReviewError(f"No emitted Lean source for step {index}: {origin}")
    source = relative(row["source"], f"snapshot of step {index}")
    if source.parts[:2] != ("sources", f"{index:03d}") or source.suffix != ".lean":
        raise ReviewError(f"Foreign source snapshot for step {index}: {source}")
    module = row["module"]
    if ((kind == "compile") != isinstance(module, str) or
            (module is not None and source != Path("sources", f"{index:03d}") / module_path(module, ".lean"))):
        raise ReviewError(f"Invalid local producer in step {index}: {module!r}")
    search = planned_search(row)
    leaf = planned_lean_leaf(row, origin_type, original)
    if module is not None and leaf != module_path(module, ".lean"):
        raise ReviewError(f"Step {index}: Lean source root does not produce declared module {module}")
    local, external = planned_imports(row, producers, search)
    active = (row["phase"] == "verifier" and kind != "run" and
              not (INACTIVE.intersection(original.parts) or original.stem.startswith("Draft")))
    if original.name != source.name:
        raise ReviewError(f"Step {index}: emitted source name differs from its origin {origin}")
    return Job(index, f"{kind} [{index}] {module or original.name}", directory / source, leaf,
               require_digest(row["sha256"], origin), local,
               tuple((edge["module"], edge["line"]) for edge in row["imports"]),
               external, row["output_root"], search,
               row["phase"], module, kind == "check" or (module is not None and module.endswith("Checks")), active,
               repo / original if origin_type == "repo" else None,
               index in unknown or any(mode == "unknown" for _, mode in external), origin)


def exporter_pin(repo: Path, declaration: dict) -> str:
    relative_root = ROOT.relative_to(REPO)
    if declaration["argv"][0] != f"$REPO/{relative_root.as_posix()}/{EXPORTER}":
        raise ReviewError("Source plan does not declare the existing named Stage 1 exporter")
    sums = direct_file(repo / relative_root / "SHA256SUMS", "Formal exporter checksums")
    matches = [line.split(None, 1)[0] for line in sums.read_text().splitlines()
               if line.split(None, 1)[1:] == [EXPORTER]]
    if len(matches) != 1:
        raise ReviewError(f"Expected one existing checksum for {EXPORTER}")
    return require_digest(matches[0], EXPORTER)


def load_plan(path: Path, repo: Path) -> Plan:
    from formal_source_plan import deferred_parser_inputs

    raw = direct_file(path, "No-Lean source plan").read_bytes()
    try:
        data = json.loads(raw)
        if data["schema"] != SCHEMA or data["lean_executed"] is not False:
            raise ReviewError(f"Expected the verifier's no-Lean {SCHEMA} plan: {path}")
        if not data["parser_cap"]:
            raise ReviewError("Source plan did not record the parser-cap activity")
        errors = [finding for finding in data["findings"] if finding["level"] == "error"]
        if errors:
            details = "; ".join(json.dumps(finding, sort_keys=True) for finding in errors[:5])
            raise ReviewError(f"No-Lean source plan has a blocking finding ({len(errors)} total): {details}")
        unknown = {finding["step"] for finding in data["findings"] if finding["level"] == "unknown"}
        steps = data["steps"]
        if not steps or any(type(row["index"]) is not int or row["index"] != i for i, row in enumerate(steps)):
            raise ReviewError("Source plan does not preserve the verifier's declared step order")
        producers: dict[tuple[str, str], list[dict]] = {}
        for row in steps:
            if row["kind"] == "compile" and row["source"]:
                producers.setdefault((row["output_root"], row["module"]), []).append(row)
        jobs = tuple(job for row in steps if (job := read_job(row, producers, unknown, repo, path.parent)) is not None)
        exporter = data["exporter"]
        # Older v1 plans did not include the special event's ordinal. The
        # current verifier emits the named exporter once, with unique inputs.
        export_index = exporter.get("index", len(steps))
        if type(export_index) is not int or not 0 <= export_index <= len(steps):
            raise ReviewError("Invalid named exporter ordinal in source plan")
        return Plan(jobs, digest(raw), exporter_pin(repo, exporter), path.with_name("active-pins.json"),
                    require_digest(data["carrier_pins_sha256"], "Active carrier pins"),
                    require_digest(data["c213_source_receipt_sha256"], "C213 canonical source receipt"),
                    path, export_index, data["parser_cap"], frozenset(deferred_parser_inputs(steps)))
    except (KeyError, TypeError, IndexError, json.JSONDecodeError) as error:
        raise ReviewError(f"Malformed {SCHEMA} source plan: {path}: {error}") from error


def source_bytes(job: Job) -> bytes:
    from formal_source_plan import import_lines

    raw = pinned_bytes(job.source, job.sha256, f"Planned Lean source {job.label}")
    if job.checkout_source is not None:
        pinned_bytes(job.checkout_source, job.sha256, f"Current checkout Lean source {job.label}")
    imports, unknown, late = import_lines(raw.decode("utf-8"))
    if tuple(imports) != job.source_imports or late or (unknown and not job.unresolved):
        raise ReviewError(f"{job.label}: import edges differ from the emitted source header")
    return raw


def verify_active_pins(plan: Plan, repo: Path) -> dict[str, str]:
    from formal_source_plan import carrier_capture, validate_pins

    pinned_bytes(plan.carrier_pins, plan.carrier_sha256, "Exact Static Active carrier pins")
    raw, pins = validate_pins(repo, plan.carrier_pins, carrier_capture)
    if digest(raw) != plan.carrier_sha256:
        raise ReviewError("Exact Static Active carrier pins changed during verification")
    return pins


def verify_parser_receipt(plan: Plan, repo: Path, active_pins: dict[str, str], jobs: tuple[Job, ...]) -> dict:
    from formal_source_plan import (
        PARSER_RECEIPT,
        PARSER_SCHEMA,
        roster_digest,
        verify_parser_roster,
    )

    path = plan.source_plan.with_name(PARSER_RECEIPT)
    raw = direct_file(path, "Passing statement-cap receipt").read_bytes()
    try:
        receipt = json.loads(raw)
        if (receipt["schema"] != PARSER_SCHEMA or receipt["plan_sha256"] != plan.sha256 or
                receipt["carrier_pins_sha256"] != plan.carrier_sha256 or receipt["active_carriers"] != active_pins):
            raise ReviewError("Statement-cap receipt does not bind this source plan and its exact Active pins")
        verify_parser_roster(plan.parser_cap, receipt, plan.deferred_parser_inputs)
        inputs = receipt["inputs"]
        if receipt["inputs_sha256"] != roster_digest(inputs):
            raise ReviewError("Statement-cap receipt digest differs from its ordered inputs")
        driver = receipt["driver"]
        if not driver["path"].startswith("$REPO/"):
            raise ReviewError("Statement-cap driver is not a checkout source")
        pinned_bytes(repo / relative(driver["path"][6:], "statement-cap driver"),
                     require_digest(driver["sha256"], "statement-cap driver"), "Statement-cap driver")
        digests = {row["path"]: require_digest(row["sha256"], row["path"]) for row in inputs}
        for job in jobs:
            kind, _, origin = job.origin.partition(":")
            name = ("$REPO/" if kind == "repo" else "$SCRATCH/") + origin
            if name in digests and digests[name] != job.sha256:
                raise ReviewError(f"{job.label}: emitted source digest differs from its statement-cap input")
    except (KeyError, TypeError, IndexError, json.JSONDecodeError) as error:
        raise ReviewError(f"Malformed passing statement-cap receipt: {path}: {error}") from error
    return {"sha256": digest(raw), "inputs_sha256": receipt["inputs_sha256"],
            "driver_sha256": driver["sha256"], "input_count": len(inputs)}


def write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def run(command: list[str], *, label: str, scratch: Path, env: dict[str, str],
        timeout: int, log: str) -> bytes:
    logfile = scratch / log
    with logfile.open("xb") as stream:
        stream.write((shlex.join(command) + "\n").encode())
        stream.flush()
        try:
            result = subprocess.run(command, cwd=scratch, env=env, timeout=timeout,
                                    capture_output=True, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            if isinstance(error, subprocess.TimeoutExpired):
                stream.write((error.stdout or b"") + (error.stderr or b""))
            raise ReviewError(f"{label}: {error}; see {logfile}") from error
        stream.write(result.stdout)
        stream.write(result.stderr)
    if result.returncode:
        raise ReviewError(f"{label} failed (exit {result.returncode}); see {logfile}")
    return result.stdout


def verify_package(model: Path, package: Path, version: str) -> dict:
    from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (
        require_model_build,
    )

    if not package.is_dir() or package.resolve() != package:
        raise ReviewError(f"Expected a direct, verified C213 package: {package}")
    try:
        return require_model_build(model, package, version)
    except (OSError, ValueError) as error:
        raise ReviewError(f"Verified C213 input refused: {error}") from error


def verify_cases(exported: Path, studio: Path, active_pins: dict[str, str]) -> dict:
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.stage1_effect_cases import (
        Stage1EffectCases,
    )

    direct_file(exported, "Fresh Stage 1 export")
    try:
        cases = Stage1EffectCases.load(exported)
        cases.verify_current_carriers(studio)
    except (OSError, ValueError) as error:
        raise ReviewError(f"Stage 1 Active carrier/export verification failed: {error}") from error
    carriers = {pin["path"]: pin["sha256"] for case in cases.cases.values()
                for pin in case["carrier_provenance"].values()}
    for path, sha in carriers.items():
        if active_pins.get((STUDIO / path).as_posix()) != sha:
            raise ReviewError(f"Exported carrier is not bound to the exact Static Active pin: {path}")
    return {"sha256": cases.plan_sha256, "case_ids": list(cases.cases), "carriers": carriers}


def snapshot_package(plan: Plan, model: Path, package: Path, scratch: Path, version: str) -> tuple[Path, Path, dict]:
    external = scratch / "c213-package"
    model_snapshot = scratch / "model.json"
    write_new(model_snapshot, direct_file(model, "Verified C213 Model JSON").read_bytes())
    c213 = verify_package(model_snapshot, package, version)
    pinned_bytes(package / C213_SOURCE_PINS, plan.c213_source_sha256, "Verified C213 canonical source receipt")
    shutil.copytree(package, external, symlinks=True)
    if verify_package(model_snapshot, external, version) != c213:
        raise ReviewError("C213 package changed while copying verified inputs to scratch")
    return external, model_snapshot, c213


def verify_external_imports(jobs: tuple[Job, ...], plan: Plan, external: Path, stdlib: Path) -> None:
    raw = pinned_bytes(external / C213_SOURCE_PINS, plan.c213_source_sha256, "Verified C213 canonical source receipt")
    try:
        receipt = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ReviewError("Malformed verified C213 canonical source receipt") from error
    if (not isinstance(receipt, dict) or receipt.get("schema") != "c213-canonical-source-pins/v1" or
            not isinstance(receipt.get("compiler_sources"), dict)):
        raise ReviewError("Invalid verified C213 canonical source receipt")
    for job in jobs:
        for name, role in job.external_imports:
            artifact = module_path(name, ".olean")
            if role == "c213":
                if artifact.with_suffix(".lean").as_posix() not in receipt["compiler_sources"]:
                    raise ReviewError(f"{job.label}: {name} is not in the verified C213 source boundary")
                direct_file(external / artifact, f"Verified C213 module {name}")
            elif role == "stdlib":
                direct_file(stdlib / artifact, f"Pinned Lean stdlib module {name}")
    for job in plan.jobs:
        if job.module is not None and (external / module_path(job.module, ".olean")).exists():
            raise ReviewError(f"Verified C213 package shadows local producer {job.module}")
    for artifact in external.rglob("*.olean"):
        if (stdlib / artifact.relative_to(external)).exists():
            raise ReviewError(f"Verified C213 package shadows pinned Lean stdlib: {artifact.relative_to(external)}")


def base_environment(scratch: Path) -> dict[str, str]:
    return {
        "HOME": str(scratch), "TMPDIR": str(scratch), "LC_ALL": "C",
        "PATH": os.pathsep.join((str(Path(sys.executable).parent), os.defpath)),
        "PYTHONDONTWRITEBYTECODE": "1", "LEAN_PATH": "",
    }


def lean_environment(env: dict[str, str], search: tuple[str, ...], caches: dict[str, Path],
                     external: Path | None = None) -> dict[str, str]:
    paths = [str(caches[key]) for key in search]
    if external is not None:
        paths.append(str(external))
    return env | {"LEAN_PATH": os.pathsep.join(paths)}


def compile_jobs(jobs: tuple[Job, ...], snapshots: dict[Job, bytes], *, scratch: Path, lean: Path,
                 env: dict[str, str], caches: dict[str, Path], external: Path, timeout: int) -> tuple[list[dict], dict[Path, str]]:
    records, compiled = [], {}
    for job in jobs:
        source_root = scratch / "sources" / f"{job.index:03d}"
        source = source_root / job.lean_leaf
        write_new(source, snapshots[job])
        command = [str(lean), f"--root={source_root}", WARNINGS]
        artifact = None
        if job.module is not None and job.output_root is not None:
            artifact = caches[job.output_root] / module_path(job.module, ".olean")
            artifact.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(artifact):
                raise ReviewError(f"{job.label}: local producer requires a fresh output: {artifact}")
            command += ["-o", str(artifact)]
        scoped_env = lean_environment(env, job.search, caches, None if job.phase == "policy" else external)
        log = f"lean-{job.index:03d}.log"
        run([*command, str(source)], label=job.label, scratch=scratch,
            env=scoped_env, timeout=timeout, log=log)
        record = {"plan_index": job.index, "job": job.label, "origin": job.origin,
                  "source_sha256": job.sha256, "local_producers": list(job.imports), "log": log}
        if artifact is not None:
            if not direct_file(artifact, f"Fresh Lean output for {job.module}").stat().st_size:
                raise ReviewError(f"Fresh Lean output is empty: {artifact}")
            # Lean module artifacts can also include .olean.private/.server and .ir.
            artifacts = {}
            for suffix in (".olean", ".olean.private", ".olean.server", ".ir"):
                path = artifact.with_suffix(suffix)
                if os.path.lexists(path):
                    sha = file_digest(direct_file(path, "Fresh Lean output"))
                    compiled[path] = artifacts[str(path.relative_to(scratch))] = sha
            record["artifacts"] = artifacts
        records.append(record)
    return records, compiled


def verify_outputs(caches: dict[str, Path], expected: dict[Path, str]) -> None:
    actual = {path for cache in caches.values() for path in cache.rglob("*")
              if not path.is_dir() or path.is_symlink()}
    if actual != expected.keys():
        raise ReviewError("Scratch local artifact roster differs from the freshly compiled producers")
    for path, sha in expected.items():
        if file_digest(direct_file(path, "Scratch Lean output")) != sha:
            raise ReviewError(f"Scratch Lean output changed after compilation: {path}")


def export_cases(scratch: Path, lean: Path, export_source: bytes, coverage_source: bytes,
                 cache: Path, env: dict[str, str], timeout: int) -> Path:
    # The script appends its own directory to LEAN_PATH. Copy the unchanged
    # script and coverage source there so it never searches the checkout.
    export_root = scratch / "exporter"
    script = export_root / EXPORTER
    write_new(script, export_source)
    write_new(export_root / f"{COVERAGE}.lean", coverage_source)
    shim = scratch / "lean-warning-as-error"
    write_new(shim, f"#!/bin/sh\nexec {shlex.quote(str(lean))} {WARNINGS} \"$@\"\n".encode())
    shim.chmod(0o700)
    output = scratch / "stage1-effect-cases.json"
    if os.path.lexists(output):
        raise ReviewError(f"Named Stage 1 exporter requires a fresh output: {output}")
    run(["/bin/sh", str(script), str(shim), str(cache), str(output)], label="Named Stage 1 exporter",
        scratch=scratch, env=env, timeout=timeout, log="stage1-export.log")
    return output


def review(plan: Plan, roots: list[str], *, scratch: Path, lean: Path,
           package: Path, model: Path, repo: Path, exporter: Path, timeout: int) -> dict:
    jobs = select(plan, roots)
    # Verify even unselected proof sources: changed import edges change selection.
    snapshots = {job: source_bytes(job) for job in plan.jobs}
    export_source = pinned_bytes(exporter, plan.exporter_sha256, "Named Stage 1 exporter")
    active_pins = verify_active_pins(plan, repo)
    parser = verify_parser_receipt(plan, repo, active_pins, jobs)
    if os.pathsep in str(scratch):
        raise ReviewError(f"Invalid Lean search directory: {scratch}")
    env = base_environment(scratch)
    version = run([str(lean), "--version"], label="Pinned Lean version probe", scratch=scratch,
                  env=env, timeout=timeout, log="lean-version.log").decode().strip()
    if not LEAN_PIN.fullmatch(version):
        raise ReviewError(f"Expected pinned Lean 4.31.0 (68218e8); got {version!r}")
    libdir = run([str(lean), "--print-libdir"], label="Pinned Lean stdlib probe", scratch=scratch,
                 env=env, timeout=timeout, log="lean-libdir.log").decode().strip()
    stdlib = Path(libdir)
    if (stdlib != lean.parent.parent / "lib/lean" or not stdlib.is_dir() or stdlib.resolve() != stdlib or
            stdlib.is_relative_to(repo)):
        raise ReviewError(f"Pinned Lean did not identify its external release stdlib: {libdir!r}")
    external, model_snapshot, c213 = snapshot_package(plan, model, package, scratch, version)
    verify_external_imports(jobs, plan, external, stdlib)
    caches = {VERIFIER_ROOT: scratch / "oleans" / "verifier", POLICY_ROOT: scratch / "oleans" / "policy"}
    for cache in caches.values():
        cache.mkdir(parents=True)
    records, compiled = compile_jobs(jobs, snapshots, scratch=scratch, lean=lean, env=env, caches=caches,
                                     external=external, timeout=timeout)
    verify_outputs(caches, compiled)
    coverage = next(job for job in export_jobs(plan) if job.module == COVERAGE)
    export_env = lean_environment(env, (POLICY_ROOT,), caches, external)
    output = export_cases(scratch, lean, export_source, snapshots[coverage], caches[VERIFIER_ROOT], export_env, timeout)
    cases = verify_cases(output, repo / STUDIO, active_pins)
    verify_outputs(caches, compiled)
    if verify_package(model_snapshot, external, version) != c213:
        raise ReviewError("Scratch C213 package changed during the review")
    for job in plan.jobs:
        source_bytes(job)
    verify_active_pins(plan, repo)
    if verify_parser_receipt(plan, repo, active_pins, jobs) != parser:
        raise ReviewError("Statement-cap receipt changed during focused review")
    pinned_bytes(exporter, plan.exporter_sha256, "Named Stage 1 exporter")
    pinned_bytes(plan.source_plan, plan.sha256, "No-Lean source plan")
    if file_digest(output) != cases["sha256"]:
        raise ReviewError("Stage 1 export digest changed after current Active carrier verification")
    return {
        "schema": "studio-active-formal-review/v1",
        "scope": "scoped-compile-and-formal-export-only",
        "source_plan_sha256": plan.sha256,
        "active_pins_sha256": plan.carrier_sha256,
        "statement_cap": parser,
        "c213_source_receipt_sha256": plan.c213_source_sha256,
        "lean_version": version,
        "c213": c213,
        "roots": roots,
        "lean_jobs": records,
        "exporter_sha256": plan.exporter_sha256,
        "stage1_effect_cases": cases,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path, help="plan.json from verify.sh --source-plan")
    parser.add_argument("--lean", required=True, type=Path, help="absolute path to the pinned Lean executable")
    parser.add_argument("--c213-package", required=True, type=Path)
    parser.add_argument("--model-json", required=True, type=Path, help="Model JSON bound to the C213 build receipt")
    parser.add_argument("--root", action="append", required=True, help="explicit local producer or check name (repeatable)")
    parser.add_argument("--scratch-parent", type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument("--timeout", type=int, default=180, help="seconds per Lean or exporter command")
    args = parser.parse_args()
    sys.path.insert(0, str(REPO))
    try:
        plan = load_plan(args.plan.absolute(), REPO)
        select(plan, args.root)
        parent = args.scratch_parent.resolve(strict=True)
        if parent.is_relative_to(REPO) or not parent.is_dir():
            raise ReviewError("Scratch evidence needs an existing directory outside the checkout")
        if not args.lean.is_absolute() or not args.lean.is_file() or not os.access(args.lean, os.X_OK):
            raise ReviewError(f"Pinned Lean executable must be an absolute executable file: {args.lean}")
        package = args.c213_package.resolve(strict=True)
        model = args.model_json.resolve(strict=True)
        if package.is_relative_to(REPO):
            raise ReviewError("Verified C213 package must be outside the checkout")
        if args.timeout < 1:
            raise ReviewError("--timeout must be positive")
        scratch = Path(tempfile.mkdtemp(prefix="active-formal-review-", dir=parent))
        print(f"Scoped Active Formal review scratch: {scratch}", flush=True)
        result = review(plan, args.root, scratch=scratch, lean=args.lean.resolve(),
                        package=package, model=model,
                        repo=REPO, exporter=ROOT / EXPORTER, timeout=args.timeout)
        receipt = scratch / "review.json"
        write_new(receipt, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    except (OSError, ValueError, ImportError) as error:
        print(f"Active Formal review refused: {error}", file=sys.stderr)
        return 1
    cases = result["stage1_effect_cases"]
    print(f"Scoped compile/export review: {', '.join(cases['case_ids'])}; SHA-256 {cases['sha256']}; {receipt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
