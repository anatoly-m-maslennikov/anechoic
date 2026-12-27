"""Emit C217 table/view layout SQL while building a checked C213 Model."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .lean_engine.model_build_receipt__shared import require_model_build
from .lean_engine.project_model_package import ENTRY
from .projection_layout__shared import record_projection_layout

C217 = Path("ENGINE_STUDIO_C200/PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217")


def build_projection_layout(
    repo, lean, model, package, formal_package, rule_package, *, effective,
):
    source = repo / C217
    if (package / f"{ENTRY}.olean").is_file() != effective:
        raise ValueError("C217 layout requires the selected C213 Model mode")
    imports, additions = (
        (f"import {ENTRY}\n", "effective_project_templates") if effective else ("", "[]")
    )
    version = subprocess.check_output([lean, "--version"], text=True).strip()
    admitted = require_model_build(model, package, version)
    with TemporaryDirectory(prefix="c213-projection-layout-") as directory:
        work = Path(directory).resolve()
        search = (work, formal_package, rule_package, package)
        env = {**os.environ, "LEAN_PATH": os.pathsep.join(map(str, search))}
        for module in ("BootstrapCarrierValidation", "NativePublicationRows"):
            subprocess.run(
                [lean, "-DwarningAsError=true", "-o", work / f"{module}.olean", f"{module}.lean"],
                cwd=source, env=env, check=True,
            )
        request, result = work / "input.json", work / "layout.json"
        request.write_text("true\n", encoding="utf-8")
        launcher = work / "RunNativeProjection.lean"
        launcher.write_text(
            imports + (source / "BuildNativeProjection.lean").read_text(encoding="utf-8")
            + f"\ndef main := runProjectionLayout {additions}\n", encoding="utf-8",
        )
        subprocess.run(
            [lean, "-DwarningAsError=true", "--run", launcher, request, result],
            cwd=work, env=env, check=True,
        )
        try:
            layout = json.loads(result.read_bytes())
        except (OSError, ValueError) as error:
            raise ValueError("Missing or invalid checked projection layout") from error
    artifact = record_projection_layout(
        model, package, version, project_config=True, layout=layout,
    )
    try:
        basis = json.loads(artifact)["basis"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("Missing checked C213 projection layout basis") from error
    if (
        basis["model_sha256"] != admitted["model_json_sha256"]
        or basis["model_build_receipt_sha256"] != admitted["build_receipt_sha256"]
    ):
        raise ValueError("Checked C213 Model build changed during projection layout generation")
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "lean", "package_root"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    package_root = args.package_root.resolve(strict=True)
    raw = build_projection_layout(
        args.repo.resolve(strict=True), args.lean.resolve(strict=True),
        package_root / "model.json", package_root / "model-package",
        package_root / "formal-package", package_root / "rule-package", effective=False,
    )
    with (package_root / "projection-layout.json").open("xb") as output:
        output.write(raw)


if __name__ == "__main__":
    main()
