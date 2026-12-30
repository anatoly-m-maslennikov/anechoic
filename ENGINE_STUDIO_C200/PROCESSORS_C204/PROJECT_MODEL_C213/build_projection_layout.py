"""Emit paired layout and atomic Stage 1 SQL from a checked C213 Model."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .lean_engine.model_build_receipt__shared import require_model_build
from .lean_engine.project_model_package import ENTRY
from .projection_artifacts.projection_layout__shared import (
    RAW_PROGRAM_FILENAME,
    record_projection_layout,
    record_projection_program,
    record_raw_publication_program,
)

C217 = Path(
    "ENGINE_STUDIO_C200/PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217"
)


_MODULES = (
    (
        "PROJECT_MODEL_C213/lean_engine",
        (
            "ProjectionJsonStringSql",
            "ProjectionJsonObjectSql",
            "ProjectionContainmentSql",
            "ProjectionTemplateSql",
            "ProjectionBodySql",
            "ProjectionMaintenanceSql",
            "ProjectionStage1Sql",
        ),
    ),
    (
        C217.name,
        (
            "BootstrapCarrierValidation",
            "NativePublicationRows",
            "Stage1PublicationSql",
            "Stage1ProjectionPlan",
            "Stage1RawPublicationPlan",
        ),
    ),
)


def build_projection_artifacts(
    repo,
    lean,
    model,
    package,
    formal_package,
    rule_package,
    *,
    effective,
):
    source = repo / C217
    if (package / f"{ENTRY}.olean").is_file() != effective:
        raise ValueError("C217 layout requires the selected C213 Model mode")
    imports, additions = (
        (f"import {ENTRY}\n", "effective_project_templates")
        if effective
        else ("", "[]")
    )
    version = subprocess.check_output([lean, "--version"], text=True).strip()
    admitted = require_model_build(model, package, version)
    with TemporaryDirectory(prefix="c213-projection-layout-") as directory:
        work = Path(directory).resolve()
        search = (work, formal_package, rule_package, package)
        env = {**os.environ, "LEAN_PATH": os.pathsep.join(map(str, search))}
        for directory, modules in _MODULES:
            for module in modules:
                subprocess.run(
                    [
                        lean,
                        "-DwarningAsError=true",
                        "-o",
                        work / f"{module}.olean",
                        f"{module}.lean",
                    ],
                    cwd=source.parent / directory,
                    env=env,
                    check=True,
                )
        result = work / "artifacts.json"
        launcher = work / "RunNativeProjection.lean"
        launcher.write_text(
            imports
            + "import Stage1ProjectionPlan\nimport Stage1RawPublicationPlan\n"
            + (source / "BuildNativeProjection.lean").read_text(
                encoding="utf-8"
            )
            + f"""\ndef main (args : List String) : IO Unit := do
  let [output] := args | throw (IO.userError "Expected Stage 1 artifact output")
  let (columns, _, templates) ← IO.ofExcept (projectionShape true {additions})
  let artifact ← IO.ofExcept (Anechoic.C217.Stage1ProjectionPlan.artifactPayload
    columns templates {additions} current_formal_hash_view)
  let raw ← IO.ofExcept (Anechoic.C217.Stage1RawPublicationPlan.artifactPayload
    columns (templates.flatMap (·.column_headings) |>.eraseDups) {additions})
  IO.FS.writeFile output (Lean.Json.mkObj [("legacy", artifact), ("raw", raw)]).compress
""",
            encoding="utf-8",
        )
        subprocess.run(
            [lean, "-DwarningAsError=true", "--run", launcher, result],
            cwd=work,
            env=env,
            check=True,
        )
        try:
            emitted = json.loads(result.read_bytes())
            layout = emitted["legacy"]["layout"]
            statements = emitted["legacy"]["statements"]
            raw = emitted["raw"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ValueError(
                "Missing or invalid checked projection artifacts"
            ) from error
    artifact = record_projection_layout(
        model,
        package,
        version,
        project_config=True,
        layout=layout,
    )
    try:
        basis = json.loads(artifact)["basis"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(
            "Missing checked C213 projection layout basis"
        ) from error
    if (
        basis["model_sha256"] != admitted["model_json_sha256"]
        or basis["model_build_receipt_sha256"]
        != admitted["build_receipt_sha256"]
    ):
        raise ValueError(
            "Checked C213 Model build changed during projection layout generation"
        )
    return (
        artifact,
        record_projection_program(
            artifact, model, package, version, statements=statements
        ),
        record_raw_publication_program(
            artifact, model, package, version, payload=raw
        ),
    )


def write_projection_artifacts(root, layout, program, raw_program):
    for name, raw in (
        ("projection-layout.json", layout),
        ("projection-program.json", program),
        (RAW_PROGRAM_FILENAME, raw_program),
    ):
        with (root / name).open("xb") as output:
            output.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "lean", "package_root"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    package_root = args.package_root.resolve(strict=True)
    artifacts = build_projection_artifacts(
        args.repo.resolve(strict=True),
        args.lean.resolve(strict=True),
        package_root / "model.json",
        package_root / "model-package",
        package_root / "formal-package",
        package_root / "rule-package",
        effective=False,
    )
    write_projection_artifacts(package_root, *artifacts)


if __name__ == "__main__":
    main()
