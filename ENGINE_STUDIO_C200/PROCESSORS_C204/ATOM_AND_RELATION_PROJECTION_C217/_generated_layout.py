"""Prepare or verify C217's layout from the paired C213 artifact."""

import json
from hashlib import sha256

from ..PROJECT_MODEL_C213.committed_basis import verify_committed_basis
from ..PROJECT_MODEL_C213.projection_layout__shared import require_projection_layout
from ._catalog import layout_guard, reflect_layout, verify_layout

MODEL_ROWS = """
WITH installed AS (
  SELECT
    coalesce((SELECT to_json(list(to_json(m) ORDER BY to_json(m)::VARCHAR))
              FROM canon.mrt_model m), '[]'::JSON)::VARCHAR AS models,
    coalesce((SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR))
              FROM canon.mrt_resolved_templates t), '[]'::JSON)::VARCHAR AS templates
), expected AS (SELECT ?::BOOLEAN AS guarded, ?::VARCHAR AS model_pin, ?::VARCHAR AS template_pin)
SELECT CASE WHEN NOT guarded THEN models END,
       CASE WHEN NOT guarded THEN templates END,
       CASE WHEN NOT guarded OR (models = model_pin AND templates = template_pin) THEN true
            ELSE error('C217 Model or Templates changed before layout install') END
FROM installed CROSS JOIN expected
"""


def _paired_layout(
    raw, artifact_digest, model, package, lean_version, *,
    model_rows, template_rows, parsed_atoms_ddl,
):
    ddl = require_projection_layout(
        raw, artifact_digest, model, package, lean_version, project_config=True,
    )
    model_bytes = model.read_bytes()
    try:
        document = json.loads(model_bytes)
        models = json.loads(model_rows)
        templates = json.loads(template_rows)
        basis = json.loads(raw)["basis"]["model_sha256"]
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("Invalid C217 Model or Template snapshot") from error
    if sha256(model_bytes).hexdigest() != basis:
        raise ValueError("C217 Model changed after layout verification")
    verify_committed_basis(basis, document, models, templates)
    return ddl, reflect_layout(ddl["definition"], ddl["view"], parsed_atoms_ddl)


def cold_layout_plan(
    raw, artifact_digest, model, package, lean_version, *,
    model_rows, template_rows, parsed_atoms_ddl,
):
    """Return unexecuted DDL and its reflected layout, not a commit receipt."""
    ddl, expected = _paired_layout(
        raw, artifact_digest, model, package, lean_version,
        model_rows=model_rows, template_rows=template_rows, parsed_atoms_ddl=parsed_atoms_ddl,
    )
    statements = [
        (MODEL_ROWS, [True, model_rows, template_rows]),
        layout_guard(None),
        (ddl["definition"], []),
        (ddl["view"], []),
        layout_guard(expected),
    ]
    return expected, statements


def verify_generated_retained_layout(
    raw, artifact_digest, model, package, lean_version, *, model_rows,
    template_rows, parsed_atoms_ddl, observed_layout,
):
    """Check an existing layout only; never rebuild, reconcile or infer readiness."""
    _, expected = _paired_layout(
        raw, artifact_digest, model, package, lean_version,
        model_rows=model_rows, template_rows=template_rows, parsed_atoms_ddl=parsed_atoms_ddl,
    )
    verify_layout(expected, observed_layout)
    return expected
