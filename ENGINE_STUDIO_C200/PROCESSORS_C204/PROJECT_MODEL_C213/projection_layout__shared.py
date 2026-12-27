"""Bind generated C217 layout DDL to one checked C213 Model build."""

import hashlib
import json

from .lean_engine.model_build_receipt__shared import require_model_build

SCHEMA = "c213-projection-layout/v1"


def _encode(document):
    return (json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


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
        or any(not isinstance(sql, str) or not sql.strip() for sql in value.values())
    ):
        raise ValueError("Expected the generated C217 table and view SQL")
    return value


def record_projection_layout(model, package, lean_version, *, project_config, layout):
    """Encode only build-side definitions; no candidate rows or fake receipts."""
    basis = _basis(model, package, lean_version, project_config=project_config)
    return _encode({"schema": SCHEMA, "basis": basis, "layout": _definitions(layout)})


def require_projection_layout(raw, expected_digest, model, package, lean_version, *, project_config):
    """Verify an inventory-bound artifact without running the Lean executable."""
    if _digest(raw) != expected_digest:
        raise ValueError("C217 layout does not match its admitted artifact digest")
    document = _object(raw, "C217 layout artifact")
    if set(document) != {"schema", "basis", "layout"}:
        raise ValueError("Invalid C217 layout artifact")
    basis = _basis(model, package, lean_version, project_config=project_config)
    if document["schema"] != SCHEMA or document["basis"] != basis:
        raise ValueError("C217 layout basis does not match the admitted Model build")
    return _definitions(document["layout"])
