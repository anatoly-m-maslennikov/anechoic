"""Seal C215 imports and captured sources from the checked Active verifier run."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

_IMPORT = re.compile(r"^(?:(?:public|meta)\s+)*import\s+([\w.]+)\s*$")
_MODULE = re.compile(r"[A-Za-z_][\w']*(?:\.[A-Za-z_][\w']*)*", re.ASCII)
_SECTION = ("Formal Access", "Formal Contract", "Formal Solution")
_COMPANIONS = (".olean.private", ".olean.server", ".ir")


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _source(repo, relative):
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or candidate.as_posix() != relative:
        raise ValueError(f"Invalid pinned Architecture carrier path: {relative}")
    source = repo / candidate
    if source.resolve(strict=True) != source or not source.is_file():
        raise ValueError(f"Expected a regular pinned Architecture carrier: {relative}")
    return source


def _declared_imports(text, name):
    _, _, section = text.partition(f"\n## {name}\n")
    section = section.split("\n## ", 1)[0].strip()
    if not section:
        return
    if not section.startswith("```lean\n") or not section.endswith("\n```"):
        raise ValueError(f"Expected a single Lean fence in {name}")
    for line in section.splitlines()[1:-1]:
        if line.startswith("``` ") or line == "```":
            raise ValueError(f"Unexpected nested Lean fence in {name}")
        if not line.strip():
            continue
        match = _IMPORT.fullmatch(line)
        if match is None:
            return
        yield match[1]


def import_roots(repo, pin_bytes):
    try:
        pins = json.loads(pin_bytes)
    except (UnicodeError, ValueError) as error:
        raise ValueError("Malformed pinned Architecture carrier inventory") from error
    if not isinstance(pins, dict) or not pins:
        raise ValueError("Expected pinned Active Architecture carrier inventory")
    roots = {"LocalSolution"}
    for relative, digest in sorted(pins.items()):
        source = _source(repo, relative)
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Pinned Architecture carrier changed: {relative}")
        sections = _SECTION
        if "-IMPORT_DECLARATION--" in source.name:
            sections = (*sections, "Formal Identity")
        text = raw.decode("utf-8")
        for name in sections:
            roots.update(_declared_imports(text, name))
    return sorted(roots)


def _module_paths(lean, search, roots):
    prefix = Path(subprocess.check_output([lean, "--print-prefix"], text=True).strip())
    syslib = (prefix / "lib" / "lean").resolve(strict=True)
    helper = Path(__file__).with_name("ArchitectureImportClosure.lean")
    env = {**os.environ, "PATH": os.pathsep.join((str(lean.parent), os.environ.get("PATH", ""))),
           "LEAN_PATH": os.pathsep.join(map(str, search))}
    output = subprocess.check_output([lean, "--run", helper, *roots], text=True, env=env)
    seen = set()
    artifacts = {}
    for line in output.splitlines():
        try:
            row = json.loads(line)
        except ValueError as error:
            raise ValueError("Malformed compiled Architecture module evidence") from error
        if not isinstance(row, list) or len(row) != 2 or not all(isinstance(item, str) for item in row):
            raise ValueError("Invalid compiled Architecture module evidence")
        name, path = row
        if name in seen or not _MODULE.fullmatch(name):
            raise ValueError(f"Unexpected compiled Architecture module: {name}")
        seen.add(name)
        relative = Path(*name.split(".")).with_suffix(".olean")
        actual = Path(path).resolve(strict=True)
        if actual == syslib / relative:
            continue
        if not any(actual == origin / relative for origin in search):
            raise ValueError(f"Architecture module is outside checked package roots: {name}")
        artifacts[relative] = actual
        for extension in _COMPANIONS:
            value = actual.with_suffix(extension)
            if value.is_file():
                artifacts[relative.with_suffix(extension)] = value
    if not set(roots) <= seen or Path("LocalSolution.olean") not in artifacts:
        raise ValueError("Missing checked Architecture import root")
    return artifacts


def _export_sources(destination, sources, receipt):
    manifest = {key: receipt[key] for key in ("source_revision", "model_sha256", "carrier_pins_sha256")}
    manifest["schema"] = "studio-architecture-sources/v1"
    manifest["modules"] = []
    destination.mkdir()
    for relative, raw, digest in sources:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(raw)
        manifest["modules"].append({"source": relative.as_posix(), "sha256": digest})
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, sort_keys=True)
        stream.write("\n")


def seal_imports(repo, lean, pin_file, search, destination, *, revision, source_destination=None):
    """Seal compiled imports against the caller's frozen source revision."""
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", revision):
        raise ValueError("Expected the full frozen Architecture source revision")
    raw_pins = pin_file.read_bytes()
    roots = import_roots(repo, raw_pins)
    search = tuple(root.resolve(strict=True) for root in search)
    paths = _module_paths(lean, search, roots)
    try:
        model = json.loads((search[-1] / "model-build-receipt.json").read_bytes())
    except (OSError, ValueError) as error:
        raise ValueError("Architecture imports require the checked Model receipt") from error
    model_digest = model.get("model_sha256") if isinstance(model, dict) else None
    if not isinstance(model_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", model_digest):
        raise ValueError("Missing checked Model digest in Architecture import build")
    receipt = {
        "schema": "studio-architecture-imports-v1",
        "platform": [sys.platform, platform.machine()],
        "model_sha256": model_digest,
        "source_revision": revision,
        "lean_version": subprocess.check_output([lean, "--version"], text=True).strip(),
        "carrier_pins_sha256": hashlib.sha256(raw_pins).hexdigest(),
        "modules": {path.as_posix(): _sha(origin) for path, origin in sorted(paths.items())},
    }
    sources = []
    if source_destination is not None:
        from capture_architecture_sources import closure_sources

        sources = closure_sources(search[0], paths)
    destination.mkdir()
    for relative, origin in sorted(paths.items()):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, target)
        if _sha(target) != receipt["modules"][relative.as_posix()]:
            raise ValueError(f"Compiled Architecture module changed during export: {relative}")
    with (destination / "receipt.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, sort_keys=True)
        stream.write("\n")
    if source_destination is not None:
        _export_sources(source_destination, sources, receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "lean", "pin_file", "scratch", "rules", "model", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True
    ).strip()
    seal_imports(
        repo,
        args.lean.resolve(strict=True),
        args.pin_file,
        (args.scratch, args.rules, args.model),
        args.destination,
        revision=revision,
        source_destination=args.destination.with_name("architecture-sources"),
    )


if __name__ == "__main__":
    main()
