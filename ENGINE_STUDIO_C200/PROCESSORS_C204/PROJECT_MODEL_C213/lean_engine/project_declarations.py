"""Compile exact Project declarations already admitted by the C213 input port."""

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from .model_build_receipt__shared import require_model_build
from .project_model_package import (
    MODULE,
    ProjectModelPackage,
    finalize_project_model,
)

ENGINE = Path(__file__).resolve().parent
LAYERS = (
    "LAYER_1_LEAN_EDSL_C224",
    "LAYER_2_ANECHOIC_ABSTRACT_MODEL_C225",
    "LAYER_3_ANECHOIC_PROJECT_MODEL_C226",
)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class SourceRevision:
    path: str
    atom_ref: str


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class AdmittedProjectDeclaration:
    source: SourceRevision
    module_name: str
    template_id: str
    viewpoint: str
    body: str
    project_parent: SourceRevision | None = None


def _canonical_modules(package: Path):
    return [
        {
            "module_name": ".".join(
                path.relative_to(package).with_suffix("").parts
            ),
            "layer": layer,
        }
        for layer, prefix in enumerate(LAYERS, 1)
        for path in sorted((package / prefix).rglob("*.olean"))
    ]


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class PreparedProjectDeclarations:
    lean: Path
    model: Path
    package: Path
    version: str
    model_sha256: str
    receipt_sha256: str
    modules: frozenset[str]
    request: bytes

    @property
    def request_sha256(self) -> str:
        return sha256(self.request).hexdigest()

    def verify_canonical_basis(self) -> None:
        basis = require_model_build(self.model, self.package, self.version)
        if (basis["model_json_sha256"], basis["build_receipt_sha256"]) != (
            self.model_sha256,
            self.receipt_sha256,
        ):
            raise ValueError(
                "Canonical Model build changed after Project compiler intake"
            )


def prepare_project_declarations(
    lean: Path,
    canonical_model: Path,
    canonical_package: Path,
    declarations: tuple[AdmittedProjectDeclaration, ...],
    *,
    pinned_lean_version: str | None = None,
) -> PreparedProjectDeclarations:
    """Materialize the request; startup can use the already verified Lean pin."""
    lean, canonical_package = (
        lean.resolve(strict=True),
        canonical_package.resolve(strict=True),
    )
    canonical_model = canonical_model.resolve(strict=True)
    version = (
        subprocess.check_output([lean, "--version"], text=True).strip()
        if pinned_lean_version is None
        else pinned_lean_version
    )
    basis = require_model_build(canonical_model, canonical_package, version)
    modules = {item.module_name for item in declarations}
    if (
        not declarations
        or len({module.casefold() for module in modules}) != len(declarations)
        or not all(MODULE.fullmatch(module) for module in modules)
    ):
        raise ValueError(
            "Expected distinct admissible C213 Project module names"
        )
    canonical = _canonical_modules(canonical_package)
    if {row["layer"] for row in canonical} != {1, 2, 3}:
        raise ValueError(
            "Expected all three verified Canonical declaration layers"
        )
    if {module.casefold() for module in modules}.intersection(
        row["module_name"].casefold() for row in canonical
    ):
        raise ValueError(
            "Project Model modules cannot replace Canonical modules"
        )
    raw = json.dumps(
        {
            "canonical": canonical,
            "declarations": [
                {
                    **vars(row),
                    "source": vars(row.source),
                    "project_parent": vars(row.project_parent)
                    if row.project_parent
                    else None,
                }
                for row in declarations
            ],
        }
    ).encode("utf-8")
    return PreparedProjectDeclarations(
        lean,
        canonical_model,
        canonical_package,
        version,
        basis["model_json_sha256"],
        basis["build_receipt_sha256"],
        frozenset(modules),
        raw,
    )


def compile_prepared_project_declarations(
    prepared: PreparedProjectDeclarations,
    destination: Path,
) -> ProjectModelPackage:
    prepared.verify_canonical_basis()
    lean, canonical_package = prepared.lean, prepared.package
    with TemporaryDirectory(
        prefix="c213-declarations-", dir=destination.parent
    ) as scratch:
        root = Path(scratch).resolve()
        inputs, result, runner = (
            root / "inputs.json",
            root / "modules.json",
            root / "run_manifest.lean",
        )
        inputs.write_bytes(prepared.request)
        runner.write_text(
            "import canonical_manifest_driver\n"
            "unsafe def main (args : List String) : IO Unit :=\n"
            "  canonical_manifest_main args\n",
            encoding="utf-8",
        )
        env = {
            **os.environ,
            "LEAN_PATH": os.pathsep.join((str(root), str(canonical_package))),
        }
        subprocess.run(
            [
                lean,
                "-DwarningAsError=true",
                "--run",
                ENGINE / "compile_project_declarations.lean",
                inputs,
                result,
                root,
                runner,
            ],
            cwd=root,
            env=env,
            check=True,
        )
        try:
            compiled = json.loads(result.read_bytes())
        except (OSError, ValueError) as error:
            raise ValueError(
                "Missing or invalid C213 compilation receipt"
            ) from error
        if (
            not isinstance(compiled, list)
            or len(compiled) != len(prepared.modules)
            or any(
                not isinstance(entry, str) or entry not in prepared.modules
                for entry in compiled
            )
            or set(compiled) != prepared.modules
        ):
            raise ValueError(
                "C213 compiler did not confirm the complete Project declaration roster"
            )
        prepared.verify_canonical_basis()
        return finalize_project_model(
            lean,
            prepared.model,
            canonical_package,
            root,
            tuple(compiled),
            destination,
        )


def compile_project_declarations(
    lean: Path,
    canonical_model: Path,
    canonical_package: Path,
    declarations: tuple[AdmittedProjectDeclaration, ...],
    destination: Path,
) -> ProjectModelPackage:
    """Compile a closed Project roster; do not publish or read carrier paths."""
    prepared = prepare_project_declarations(
        lean, canonical_model, canonical_package, declarations
    )
    return compile_prepared_project_declarations(prepared, destination)
