"""Stage 1 metadata for the two admitted lifecycle tools."""

from .decision_requests import CHANGE_STATUS, CREATE_UPDATE


def tool_catalog():
    return [
        {
            "name": CREATE_UPDATE,
            "description": "Create, revise, copy, or edit a Specification Draft under the selected Project Model.",
            "inputSchema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "atom_id": {"type": ["string", "null"]},
                    "copy": {"type": "boolean"},
                    "edit": {"type": "boolean"},
                    "expected_updated_at": {"type": ["string", "null"]},
                    "remove_relations": {"type": "null"},
                    "header": {"type": ["object", "null"]},
                    "summary": {"type": ["string", "null"]},
                    "content": {"type": ["string", "null"]},
                },
            },
        },
        {
            "name": CHANGE_STATUS,
            "description": "Change the Current or exact Specification revision's status under the shipped Canonical Model.",
            "inputSchema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["atom_id", "target_status"],
                "properties": {
                    "atom_id": {"type": "string"},
                    "version": {"type": ["integer", "null"], "minimum": 1},
                    "target_status": {"type": "string"},
                },
            },
        },
    ]
