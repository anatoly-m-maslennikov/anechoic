"""Compile and seal the exact checked Architecture sources on Linux."""

import hashlib
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

from pydantic import BaseModel, ConfigDict

_MANIFEST = "manifest.json"
_MODULE = re.compile(r"[A-Za-z_][\w']*(?:/[A-Za-z_][\w']*)*\.lean", re.ASCII)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


class CheckedArchitectureSources(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    evidence: Path
    revision: str
    model_digest: str
    carrier_pins_digest: str

    @property
    def sources(self):
        return self.evidence / "architecture-sources"

    @property
    def carrier_pins(self):
        return self.evidence / "static-active-carriers.json"

    def require(self):
        if (self.evidence / "static.exit").read_bytes() != b"0\n":
            raise ValueError(
                "Linux Architecture requires passing configured Static"
            )
        if _sha(self.carrier_pins.read_bytes()) != self.carrier_pins_digest:
            raise ValueError(
                "Linux Architecture carrier pins differ from Static"
            )
        manifest = json.loads((self.sources / _MANIFEST).read_bytes())
        expected = {
            "schema": "studio-architecture-sources/v1",
            "source_revision": self.revision,
            "model_sha256": self.model_digest,
            "carrier_pins_sha256": self.carrier_pins_digest,
        }
        if (
            not isinstance(manifest, dict)
            or {
                name: value
                for name, value in manifest.items()
                if name != "modules"
            }
            != expected
        ):
            raise ValueError(
                "Architecture sources do not bind the frozen candidate"
            )
        return _checked_modules(self.sources, manifest.get("modules"))


def _checked_modules(root, rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing checked Architecture source modules")
    modules = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"source", "sha256"}:
            raise ValueError("Invalid Architecture source row")
        relative = row["source"]
        if not isinstance(relative, str) or not _MODULE.fullmatch(relative):
            raise ValueError(f"Invalid Architecture source path: {relative!r}")
        source = root / relative
        if relative in modules or _sha(source.read_bytes()) != row["sha256"]:
            raise ValueError(
                f"Changed or duplicated Architecture source: {relative}"
            )
        modules[relative] = row["sha256"]
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    }
    if actual != {_MANIFEST, *modules}:
        raise ValueError("Architecture sources differ from the exact manifest")
    return tuple(modules.items())


def compile_and_seal(
    inputs, modules, repo, lean, rules, model, cache, destination
):
    if inputs.require() != modules:
        raise ValueError(
            "Architecture sources changed before Linux compilation"
        )
    cache.mkdir()
    search = (cache, rules, model)
    env = {**os.environ, "LEAN_PATH": os.pathsep.join(map(str, search))}
    for relative, _ in modules:
        target = cache / Path(relative).with_suffix(".olean")
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                lean,
                f"--root={inputs.sources}",
                "-o",
                target,
                inputs.sources / relative,
            ],
            check=True,
            env=env,
        )
    if inputs.require() != modules:
        raise ValueError(
            "Architecture sources changed during Linux compilation"
        )
    script = (
        repo
        / "_anechoic_anechoic/ENGINE_STUDIO_C200/_SPEC/FORMAL_LEAN"
        / "programmatic-endpoints/seal_architecture_imports.py"
    )
    spec = importlib.util.spec_from_file_location(
        "studio_architecture_seal", script
    )
    if spec is None or spec.loader is None:
        raise ValueError("Cannot load the frozen Architecture sealer")
    sealer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sealer)
    sealer.seal_imports(
        repo,
        lean,
        inputs.carrier_pins,
        search,
        destination,
        revision=inputs.revision,
    )
