"""Select an admitted private target without inspecting client host paths."""

import json
import re
from dataclasses import field
from unicodedata import category
from urllib.parse import unquote_to_bytes

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

BINDING_SCOPE_KEY = "anechoic.mcp.binding"
_SELECTOR_KEYS = {"project_folder", "session_id"}
_BAD_ESCAPE = re.compile(rb"%(?![0-9a-fA-F]{2})")
_BEARER = re.compile(r"[A-Za-z0-9._~+/\-]+=*")


@dataclass(
    frozen=True,
    config=ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True),
)
class ProjectBinding:
    root: str
    instance: str
    token: str = field(repr=False)


def _text(value):
    return isinstance(value, str) and all(
        category(char) not in {"Cc", "Cs"} for char in value
    )


def _folder(path):
    return (
        _text(path)
        and path.startswith("/")
        and (
            path == "/"
            or all(part not in {"", ".", ".."} for part in path[1:].split("/"))
        )
    )


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate binding key")
    return obj


def _binding(row):
    if not isinstance(row, dict) or row.keys() != {
        "root",
        "instance",
        "token",
    }:
        raise ValueError("Invalid binding shape")
    root, instance, token = (row[key] for key in ("root", "instance", "token"))
    if not (
        _folder(root)
        and _text(instance)
        and instance.strip(" ")
        and isinstance(token, str)
        and _BEARER.fullmatch(token)
    ):
        raise ValueError("Invalid binding value")
    return ProjectBinding(root=root, instance=instance, token=token)


def load_bindings(raw):
    """Read only C201's launch input; errors must not disclose a credential."""
    try:
        settings = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(settings, dict) or not settings:
            raise ValueError("Expected binding object")
        if not all(map(_folder, settings)):
            raise ValueError("Invalid host folder")
        return {folder: _binding(row) for folder, row in settings.items()}
    except ValueError, RecursionError:
        raise ValueError("Invalid ANECHOIC_MCP_BINDINGS") from None


def public_selection(query):
    """Return the exact decoded pair or refuse the whole query."""
    pairs = query.split(b"&")
    if len(pairs) != 2 or _BAD_ESCAPE.search(query):
        raise ValueError("Invalid public selector")
    fields = {}
    for pair in pairs:
        key, separator, value = pair.partition(b"=")
        if not separator:
            raise ValueError("Invalid public selector")
        fields[_decode(key)] = _decode(value)
    if fields.keys() != _SELECTOR_KEYS:
        raise ValueError("Invalid public selector")
    folder, client_id = fields["project_folder"], fields["session_id"]
    if not (_folder(folder) and _text(client_id) and client_id.strip(" ")):
        raise ValueError("Invalid public selector")
    return folder, client_id


def _decode(value):
    return unquote_to_bytes(value.replace(b"+", b" ")).decode("utf-8")
