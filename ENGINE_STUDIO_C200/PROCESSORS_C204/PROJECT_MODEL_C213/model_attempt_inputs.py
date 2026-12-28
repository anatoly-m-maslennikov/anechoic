"""Pure pre-compile evidence for C213's regular Project Model inputs.

This intentionally has no database write: the current C213 `build_model` batch is
only the publication transaction, while `canon.ops_model_attempts` needs a
separately authorized, settled write before Lean starts.
"""

import hashlib
import json
from dataclasses import asdict

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from .lean_engine.project_declarations import PreparedProjectDeclarations
from .project_config_inputs import PublishedDeclaration

_FORMAL_BLOCK_TYPE = "Formal Declaration"


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class AtomPin:
    atom_id: str
    version: int


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class FormalSource:
    atom_id: str
    block_type: str
    bytes: str


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ProjectModelAttemptInputs:
    """The exact selected Project Config Formal blocks passed to Lean."""

    selected_atoms: tuple[AtomPin, ...]
    selected_formal_blocks: tuple[FormalSource, ...]
    formal_source_hash: str

    def input_basis(self) -> dict[str, object]:
        """Return a fresh JSON-compatible C213 attempt basis payload."""
        return {
            "build_type": "project_model",
            "selected_atoms": [asdict(item) for item in self.selected_atoms],
            "selected_formal_blocks": [
                asdict(item) for item in self.selected_formal_blocks
            ],
            "formal_source_hash": self.formal_source_hash,
        }


def _pin(atom_ref: str) -> tuple[str, int]:
    atom_id, separator, revision = atom_ref.rpartition("@")
    if (
        not separator
        or not atom_id
        or not revision.isdecimal()
        or int(revision) <= 0
    ):
        raise ValueError(
            "Project Model source must have an Atom ID and version"
        )
    return atom_id, int(revision)


def _formal_source_hash(blocks: tuple[FormalSource, ...]) -> str:
    """Hash ordered source identity and exact UTF-8 Formal block content.

    Revision numbers are deliberately absent: they are provenance pins, not
    Formal source identity. Consequently revision-only and prose-only changes
    preserve this code hash when the selected Formal bytes are unchanged.
    """
    encoded = json.dumps(
        [asdict(block) for block in blocks],
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def capture_project_model_attempt_inputs(
    declarations: tuple[PublishedDeclaration, ...],
) -> ProjectModelAttemptInputs:
    """Capture C213's actual typed selection before it is rendered for Lean."""
    if not declarations:
        raise ValueError(
            "Project Model attempt requires selected declarations"
        )
    selected_atoms = []
    selected_formal_blocks = []
    for declaration in declarations:
        atom_id, version = _pin(declaration.source.atom_ref)
        formal = declaration.formal_declaration
        if not formal:
            raise ValueError("Project Model Formal Declaration is missing")
        selected_atoms.append(AtomPin(atom_id, version))
        selected_formal_blocks.append(
            FormalSource(atom_id, _FORMAL_BLOCK_TYPE, formal)
        )
    blocks = tuple(selected_formal_blocks)
    return ProjectModelAttemptInputs(
        tuple(selected_atoms), blocks, _formal_source_hash(blocks)
    )


def compiler_attempt_basis(
    declarations: tuple[PublishedDeclaration, ...],
    prepared: PreparedProjectDeclarations,
) -> dict[str, object]:
    """Bind exact ordered selected sources to the request Lean will consume."""
    selected = capture_project_model_attempt_inputs(declarations)
    try:
        request = json.loads(prepared.request)["declarations"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("Invalid prepared C213 compiler request") from error
    if not isinstance(request, list) or len(request) != len(declarations):
        raise ValueError(
            "Prepared C213 compiler request differs from selected inputs"
        )
    modules = []
    for declaration, row in zip(declarations, request, strict=True):
        if (
            not isinstance(row, dict)
            or row.get("source") != vars(declaration.source)
            or row.get("body") != declaration.body
            or row.get("template_id") != declaration.template_id
            or row.get("viewpoint") != declaration.viewpoint
            or row.get("project_parent") is not None
            or not isinstance(row.get("module_name"), str)
            or row["module_name"] not in prepared.modules
        ):
            raise ValueError(
                "Prepared C213 compiler declaration differs from selected input"
            )
        modules.append(
            {
                "source": vars(declaration.source).copy(),
                "module_name": row["module_name"],
                "template_id": declaration.template_id,
                "viewpoint": declaration.viewpoint,
            }
        )
    if len({item["module_name"] for item in modules}) != len(modules):
        raise ValueError("Prepared C213 compiler modules are not distinct")
    return {
        **selected.input_basis(),
        "selected_modules": modules,
        "canonical_model_sha256": prepared.model_sha256,
        "canonical_build_receipt_sha256": prepared.receipt_sha256,
        "compiler_request_sha256": prepared.request_sha256,
    }
