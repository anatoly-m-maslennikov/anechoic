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
    label: str
    source: Path
    sha256: str
    imports: tuple[str, ...]
    module: str | None = None
    proof: bool = False
    active_root: bool = False


@dataclass(frozen=True)
class Plan:
    jobs: tuple[Job, ...]
    sha256: str
    exporter_sha256: str


def select(plan: Plan, names: list[str]) -> tuple[Job, ...]:
    """Take the reverse cone of explicit roots, then close proofs/export over producers."""
    if not names or len(names) != len(set(names)):
        raise ReviewError("Select distinct Active producer names using --root")
    producers: dict[str, Job] = {}
    for job in plan.jobs:
        for dependency in job.imports:
            if dependency not in producers:
                raise ReviewError(f"{job.label}: missing or later local producer {dependency}")
        if job.module is not None:
            module_path(job.module, ".olean")
            if job.module in producers:
                raise ReviewError(f"Duplicate local producer {job.module}")
            producers[job.module] = job
    for name in names:
        if name not in producers:
            raise ReviewError(f"Root {name!r} has no local producer in the Active source plan")
        if not producers[name].active_root:
            raise ReviewError(f"Root {name!r} is not an Active review root in the source plan")
    for name in EXPORT_INPUTS:
        if name not in producers:
            raise ReviewError(f"Named Stage 1 exporter is missing local producer {name}")

    affected = set(names)
    proofs = set()
    for job in plan.jobs:
        if affected.isdisjoint(job.imports):
            continue
        if job.module is not None:
            affected.add(job.module)
        if job.proof:
            proofs.add(job)
    needed = set(names).union(EXPORT_INPUTS)
    for job in reversed(plan.jobs):
        if job in proofs or job.module in needed:
            needed.update(job.imports)
    return tuple(job for job in plan.jobs if job in proofs or job.module in needed)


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


def verify_cases(exported: Path, studio: Path) -> dict:
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.stage1_effect_cases import (
        Stage1EffectCases,
    )

    direct_file(exported, "Fresh Stage 1 export")
    try:
        cases = Stage1EffectCases.load(exported)
        cases.verify_current_carriers(studio)
    except (OSError, ValueError) as error:
        raise ReviewError(f"Stage 1 Active carrier/export verification failed: {error}") from error
    return {
        "sha256": cases.plan_sha256,
        "case_ids": list(cases.cases),
        "carriers": {
            pin["path"]: pin["sha256"]
            for case in cases.cases.values()
            for pin in case["carrier_provenance"].values()
        },
    }


def review(plan: Plan, roots: list[str], *, scratch: Path, lean: Path,
           package: Path, model: Path, repo: Path, exporter: Path, timeout: int) -> dict:
    jobs = select(plan, roots)
    # Verify even unselected proof sources: changed import edges could change selection.
    snapshots = {
        job: pinned_bytes(job.source, job.sha256, f"Planned Lean source {job.label}")
        for job in plan.jobs
    }
    export_source = pinned_bytes(exporter, plan.exporter_sha256, "Named Stage 1 exporter")
    cache = scratch / "oleans"
    external = scratch / "c213-package"
    cache.mkdir()
    if os.pathsep in str(scratch):
        raise ReviewError(f"Invalid Lean search directory: {scratch}")
    env = {
        "HOME": str(scratch),
        "TMPDIR": str(scratch),
        "PATH": os.pathsep.join((str(Path(sys.executable).parent), os.defpath)),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LEAN_PATH": os.pathsep.join((str(cache), str(external))),
    }
    version = run([str(lean), "--version"], label="Pinned Lean version probe", scratch=scratch,
                  env=env, timeout=timeout, log="lean-version.log").decode().strip()
    if not LEAN_PIN.fullmatch(version):
        raise ReviewError(f"Expected pinned Lean 4.31.0 (68218e8); got {version!r}")
    model_bytes = direct_file(model, "Verified C213 Model JSON").read_bytes()
    model_snapshot = scratch / "model.json"
    write_new(model_snapshot, model_bytes)
    c213 = verify_package(model_snapshot, package, version)
    shutil.copytree(package, external, symlinks=True)
    if verify_package(model_snapshot, external, version) != c213:
        raise ReviewError("C213 package changed while copying verified inputs to scratch")
    for job in plan.jobs:
        if job.module is not None and (external / module_path(job.module, ".olean")).exists():
            raise ReviewError(f"Verified C213 package shadows local producer {job.module}")

    records = []
    compiled: dict[str, str] = {}
    for number, job in enumerate(jobs, 1):
        source_root = scratch / "sources" / f"{number:03d}"
        source = source_root / (module_path(job.module, ".lean") if job.module else job.source.name)
        write_new(source, snapshots[job])
        command = [str(lean), f"--root={source_root}", WARNINGS]
        if job.module is not None:
            output = cache / module_path(job.module, ".olean")
            output.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(output):
                raise ReviewError(f"Local producer requires a fresh output: {output}")
            command += ["-o", str(output)]
        log = f"lean-{number:03d}.log"
        run([*command, str(source)], label=job.label, scratch=scratch,
            env=env, timeout=timeout, log=log)
        record = {"job": job.label, "source_sha256": job.sha256, "log": log}
        if job.module is not None:
            if not direct_file(output, f"Fresh Lean output for {job.module}").stat().st_size:
                raise ReviewError(f"Fresh Lean output is empty: {output}")
            compiled[job.module] = record["olean_sha256"] = file_digest(output)
        records.append(record)

    def verify_outputs() -> None:
        actual = {path.relative_to(cache) for path in cache.rglob("*.olean")}
        expected = {module_path(module, ".olean"): sha for module, sha in compiled.items()}
        if actual != expected.keys():
            raise ReviewError("Scratch local .olean roster differs from the freshly compiled producers")
        for path, sha in expected.items():
            if file_digest(direct_file(cache / path, "Scratch Lean output")) != sha:
                raise ReviewError(f"Scratch Lean output changed after compiling {path}")

    verify_outputs()
    # The exporter adds its own directory to LEAN_PATH. Run the same bytes from
    # an otherwise empty directory, with only the exact checked coverage source.
    export_root = scratch / "exporter"
    script = export_root / EXPORTER
    write_new(script, export_source)
    coverage = next(job for job in jobs if job.module == COVERAGE)
    write_new(export_root / f"{COVERAGE}.lean", snapshots[coverage])
    shim = scratch / "lean-warning-as-error"
    write_new(shim, f"#!/bin/sh\nexec {shlex.quote(str(lean))} {WARNINGS} \"$@\"\n".encode())
    shim.chmod(0o700)
    output = scratch / "stage1-effect-cases.json"
    if os.path.lexists(output):
        raise ReviewError(f"Named Stage 1 exporter requires a fresh output: {output}")
    run(["/bin/sh", str(script), str(shim), str(cache), str(output)], label="Named Stage 1 exporter",
        scratch=scratch, env=env, timeout=timeout, log="stage1-export.log")
    cases = verify_cases(output, repo / STUDIO)
    verify_outputs()
    if verify_package(model_snapshot, external, version) != c213:
        raise ReviewError("Scratch C213 package changed during the review")
    for job in plan.jobs:
        pinned_bytes(job.source, job.sha256, f"Planned Lean source {job.label}")
    pinned_bytes(exporter, plan.exporter_sha256, "Named Stage 1 exporter")
    if file_digest(output) != cases["sha256"]:
        raise ReviewError("Stage 1 export digest changed after current Active carrier verification")
    return {
        "schema": "studio-active-formal-review/v1",
        "scope": "scoped-compile-and-formal-export-only",
        "source_plan_sha256": plan.sha256,
        "lean_version": version,
        "c213": c213,
        "roots": roots,
        "lean_jobs": records,
        "exporter_sha256": plan.exporter_sha256,
        "stage1_effect_cases": cases,
    }
