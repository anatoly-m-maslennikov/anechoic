"""Bind C217 layout and atomic projection SQL to a checked C213 Model."""

import hashlib
import json
from enum import Enum

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ..lean_engine.model_build_receipt__shared import require_model_build

SCHEMA = "c213-projection-layout/v1"
PROGRAM_SCHEMA = "c213-stage1-projection-program/v1"
RAW_PROGRAM_SCHEMA = "c217-raw-publication-program/v1"
RAW_PROGRAM_FILENAME = "raw-publication-program.json"


class _Slot(Enum):
    PROJECT = "project_path"
    ATTEMPT = "attempt"
    GENERATION = "generation"
    MODEL = "model"
    ARTIFACT = "artifact"


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class CheckedProjectionProgram:
    model_digest: str
    artifact_digest: str
    statements: tuple

    def bind(self, *, project_path, attempt, generation):
        """Bind only runtime facts, never replace literal strings or rerun Lean."""
        pins = {
            _Slot.PROJECT: project_path,
            _Slot.ATTEMPT: attempt,
            _Slot.GENERATION: generation,
            _Slot.MODEL: self.model_digest,
            _Slot.ARTIFACT: self.artifact_digest,
        }
        if any(
            not isinstance(item, str) or not item for item in pins.values()
        ):
            raise ValueError("Missing C217 projection execution binding")
        return tuple(
            (
                sql,
                tuple(
                    pins[p] if isinstance(p, _Slot) else p for p in parameters
                ),
            )
            for sql, parameters in self.statements
        )

    def loader_grant(self, guards):
        """Encode verified steps for the inherited startup roster, not EP38."""
        return {
            "model": self.model_digest,
            "artifact": self.artifact_digest,
            "statements": [
                {
                    "sql": sql,
                    "parameters": [
                        {"bind": p.value} if isinstance(p, _Slot) else p
                        for p in params
                    ],
                }
                for sql, params in (*guards, *self.statements)
            ],
        }


def _encode(document):
    return (
        json.dumps(
            document, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        + "\n"
    ).encode()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _object(raw, label):
    try:
        document = json.loads(raw)
    except (ValueError, UnicodeError) as error:
        raise ValueError(f"Invalid {label} JSON") from error
    if not isinstance(document, dict):
        raise ValueError(f"Expected a {label} object")
    return document


def _basis(model, package, lean_version, *, project_config):
    if type(project_config) is not bool:
        raise ValueError("Expected the admitted C217 layout mode")
    pinned = require_model_build(model, package, lean_version)
    raw = model.read_bytes()
    if _digest(raw) != pinned["model_json_sha256"]:
        raise ValueError("Model changed while binding the projection layout")
    templates = _object(raw, "checked Model").get("templates")
    if not isinstance(templates, list) or not templates:
        raise ValueError("Expected the checked Model's resolved Templates")
    return {
        "model_sha256": pinned["model_json_sha256"],
        "model_build_receipt_sha256": pinned["build_receipt_sha256"],
        "templates_sha256": _digest(_encode(templates)),
        "project_config": project_config,
    }


def _definitions(value):
    if (
        not isinstance(value, dict)
        or set(value) != {"definition", "view"}
        or any(
            not isinstance(sql, str) or not sql.strip()
            for sql in value.values()
        )
    ):
        raise ValueError("Expected the generated C217 table and view SQL")
    return value


def record_projection_layout(
    model, package, lean_version, *, project_config, layout
):
    """Encode only build-side definitions; no candidate rows or fake receipts."""
    basis = _basis(model, package, lean_version, project_config=project_config)
    return _encode(
        {"schema": SCHEMA, "basis": basis, "layout": _definitions(layout)}
    )


def require_projection_layout(
    raw, expected_digest, model, package, lean_version, *, project_config
):
    """Verify an inventory-bound artifact without running the Lean executable."""
    if _digest(raw) != expected_digest:
        raise ValueError(
            "C217 layout does not match its admitted artifact digest"
        )
    document = _object(raw, "C217 layout artifact")
    if set(document) != {"schema", "basis", "layout"}:
        raise ValueError("Invalid C217 layout artifact")
    basis = _basis(model, package, lean_version, project_config=project_config)
    if document["schema"] != SCHEMA or document["basis"] != basis:
        raise ValueError(
            "C217 layout basis does not match the admitted Model build"
        )
    return _definitions(document["layout"])


def _parameter(value):
    if type(value) in (str, int, bool, type(None)):
        return value
    if (
        isinstance(value, dict)
        and set(value) == {"bind"}
        and isinstance(value["bind"], str)
    ):
        try:
            return _Slot(value["bind"])
        except ValueError as error:
            raise ValueError("Unknown C217 projection binding slot") from error
    raise ValueError("Invalid C217 projection parameter")


def _program(value):
    if not isinstance(value, list) or not value:
        raise ValueError("Expected the generated C217 atomic statements")
    statements = []
    for statement in value:
        if (
            not isinstance(statement, dict)
            or set(statement) != {"sql", "parameters"}
            or not isinstance(statement["sql"], str)
            or not statement["sql"].strip()
            or not isinstance(statement["parameters"], list)
        ):
            raise ValueError("Invalid C217 atomic projection statement")
        statements.append(
            (statement["sql"], tuple(map(_parameter, statement["parameters"])))
        )
    if statements[-1][1] != (
        _Slot.GENERATION,
        _Slot.MODEL,
        _Slot.ARTIFACT,
        _Slot.ATTEMPT,
    ):
        raise ValueError("Missing exact C217 projection result slot bindings")
    bindings = {
        p
        for _, params in statements[:-1]
        for p in params
        if isinstance(p, _Slot)
    }
    if bindings != {_Slot.PROJECT}:
        raise ValueError("Invalid C217 projection body bindings")
    return tuple(statements)


def record_projection_program(
    layout_raw, model, package, lean_version, *, statements
):
    """Pair generated SQL with the exact layout bytes that accompany it."""
    layout_digest = _digest(layout_raw)
    require_projection_layout(
        layout_raw,
        layout_digest,
        model,
        package,
        lean_version,
        project_config=True,
    )
    _program(statements)
    return _encode(
        {
            "schema": PROGRAM_SCHEMA,
            "basis": _object(layout_raw, "C217 layout")["basis"],
            "layout_sha256": layout_digest,
            "statements": statements,
        }
    )


def require_projection_program(
    raw,
    expected_digest,
    layout_raw,
    layout_digest,
    model,
    package,
    lean_version,
):
    """Verify the inventory-pinned pair and return an immutable SQL program."""
    if _digest(raw) != expected_digest:
        raise ValueError(
            "C217 program does not match its admitted artifact digest"
        )
    document = _object(raw, "C217 projection program")
    if set(document) != {"schema", "basis", "layout_sha256", "statements"}:
        raise ValueError("Invalid C217 projection program artifact")
    require_projection_layout(
        layout_raw,
        layout_digest,
        model,
        package,
        lean_version,
        project_config=True,
    )
    basis = _object(layout_raw, "C217 layout")["basis"]
    if (
        document["schema"] != PROGRAM_SCHEMA
        or document["layout_sha256"] != layout_digest
        or document["basis"] != basis
    ):
        raise ValueError(
            "C217 program basis does not match the admitted layout and Model"
        )
    return CheckedProjectionProgram(
        basis["model_sha256"],
        expected_digest,
        _program(document["statements"]),
    )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class CheckedRawPublicationProgram:
    model_digest: str
    artifact_digest: str
    payload: bytes
    payload_digest: str
    layout_digest: str


def _raw_envelope(layout_raw, layout_digest, model, package, lean_version):
    require_projection_layout(
        layout_raw,
        layout_digest,
        model,
        package,
        lean_version,
        project_config=True,
    )
    return {
        "schema": RAW_PROGRAM_SCHEMA,
        "basis": _object(layout_raw, "C217 layout")["basis"],
        "layout_sha256": layout_digest,
    }


def _raw_payload(payload):
    if (
        not isinstance(payload, dict)
        or set(payload) != {"version", "statements"}
        or type(payload["version"]) is not int
        or payload["version"] != 1
        or not isinstance(payload["statements"], list)
        or not payload["statements"]
    ):
        raise ValueError("Invalid checked C217 raw publication payload")
    return _encode(payload)


def record_raw_publication_program(
    layout_raw, model, package, lean_version, *, payload
):
    envelope = _raw_envelope(
        layout_raw, _digest(layout_raw), model, package, lean_version
    )
    _raw_payload(payload)
    return _encode({**envelope, "payload": payload})


def require_raw_publication_program(
    raw,
    expected_digest,
    layout_raw,
    layout_digest,
    model,
    package,
    lean_version,
):
    """Admit raw SQL separately, with the same layout and Model as the package."""
    if _digest(raw) != expected_digest:
        raise ValueError(
            "C217 raw program does not match its admitted artifact digest"
        )
    document = _object(raw, "C217 raw publication program")
    envelope = _raw_envelope(
        layout_raw, layout_digest, model, package, lean_version
    )
    if set(document) != {*envelope, "payload"} or any(
        document[key] != value for key, value in envelope.items()
    ):
        raise ValueError(
            "C217 raw program basis does not match the admitted layout and Model"
        )
    payload = _raw_payload(document["payload"])
    return CheckedRawPublicationProgram(
        envelope["basis"]["model_sha256"],
        expected_digest,
        payload,
        _digest(payload),
        layout_digest,
    )
