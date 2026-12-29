"""Decode only data in the admitted Project and Active Component identities."""

import json
import re

COMPONENT = re.compile(r"C[0-9]+", re.ASCII)
_TIER_ONE = "01_TIER_1_ARCHITECTURE"
_DEFAULT_LAYOUT = {
    "0": ".",
    "1": _TIER_ONE,
    "2+": "_{viewpoint}/{subviewpoints}",
}
_FIELDS = "def componentIdentity : AuthoredComponentIdentity where\n"
_ROSTER = "\ndef direct_endpoints : List (String × EndpointIdentity) :=\n"
_PREAMBLES = {
    f"import {module}\n\nopen Anechoic.Programmatic"
    for module in ("StudioComponentIdentity", "BetaComponentIdentity")
}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated key in declaration literal")
    return result


def _not_json(value):
    raise ValueError(f"Invalid declaration literal: {value}")


def _literal(text):
    try:
        return json.loads(
            text, object_pairs_hook=_unique, parse_constant=_not_json
        )
    except json.JSONDecodeError as error:
        raise ValueError("Malformed JSON in declaration Identity") from error


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a declaration literal object")
    return value


def _section(sections):
    text = sections.get("Formal Identity", "").strip()
    if not text.startswith("```lean\n") or not text.endswith("\n```"):
        raise ValueError("Expected a fenced Formal Identity")
    code = text[len("```lean\n") : -len("\n```")]
    if "```" in code:
        raise ValueError("Expected exactly one Formal Identity fence")
    return code


def _pair(code, first, second):
    value = code.removeprefix("import Lean\n\nopen Lean\n\n" + first)
    if value == code:
        raise ValueError("Expected a literal declaration Identity")
    left, right = value.split("\n\n" + second)
    return _object(_literal(left)), _object(_literal(right))


def project_layout(sections, *, control, prefix):
    identity, settings = _pair(
        _section(sections),
        "def projectIdentity : Lean.Json := json% ",
        "def projectStartupSettings : Lean.Json := json% ",
    )
    name = identity.get("name")
    parameters = _object(settings.get("parameters", {}))
    marker = _object(parameters.get("root", {})).get("prefix")
    if (
        identity.keys() != {"id", "name"}
        or identity["id"] != "C00"
        or not isinstance(name, str)
        or not name.strip()
        or name != settings.get("name")
        or prefix != settings.get("prefix")
        or marker not in ("underscore", "dot")
        or control.name
        != ("_" if marker == "underscore" else ".")
        + "anechoic_"
        + name.casefold()
    ):
        raise ValueError("Project Identity differs from the admitted C00 root")
    if "folder_layout" not in parameters:
        return _TIER_ONE
    layout = _object(
        _object(parameters["folder_layout"]).get("active_spec_by_tier")
    )
    tier = layout.get("1")
    if (
        not isinstance(tier, str)
        or not re.fullmatch(r"01_[A-Z][A-Z0-9_]{0,251}", tier)
        or re.search(r"_C[0-9]+$", tier)
        or layout != {**_DEFAULT_LAYOUT, "1": tier}
    ):
        raise ValueError("Malformed authored Active SPEC folder layout")
    return tier


def _field(line, label):
    prefix = f"  {label} := "
    if not line.startswith(prefix):
        raise ValueError(f"Expected Component Identity field {label}")
    return line[len(prefix) :]


def _typed(code):
    preamble, body = code.split(_FIELDS)
    fields, separator, roster = body.partition(_ROSTER)
    if separator:
        endpoint = "\nopen Anechoic.Programmatic.Endpoint (EndpointIdentity)"
        if not preamble.strip().endswith(endpoint):
            raise ValueError("Unsupported Component roster preamble")
        preamble = preamble.strip().removesuffix(endpoint)
        if (
            not (
                roster.strip().startswith("[") and roster.strip().endswith("]")
            )
            or _ROSTER in roster
        ):
            raise ValueError("Expected at most one literal Endpoint roster")
    if preamble.strip() not in _PREAMBLES:
        raise ValueError("Unsupported Component Identity preamble")
    identifier, parent, name, ordered, layer, flags, *extra = fields.strip(
        "\n"
    ).splitlines()
    if extra:
        number, execution = extra
        if not re.fullmatch(
            r"some -?[0-9]+", _field(number, "order_number")
        ) or _field(execution, "execution") not in {
            'some "In-Process"',
            'some "Process"',
            'some "Multi-Process"',
        }:
            raise ValueError("Unsupported Component Order fields")
    viewpoints = _literal(_field(flags, "viewpoint_whitelist"))
    if (
        _field(ordered, "ordered") not in {"true", "false"}
        or not re.fullmatch(r"none|some [0-9]+", _field(layer, "layer"))
        or not isinstance(viewpoints, list)
        or any(not isinstance(view, str) for view in viewpoints)
    ):
        raise ValueError("Unsupported Component Identity fields")
    return tuple(
        _literal(_field(line, label))
        for line, label in (
            (identifier, "component_id"),
            (parent, "parent"),
            (name, "name"),
        )
    )


def component_identity(sections):
    code = _section(sections)
    if code.startswith("import Lean\n"):
        identity, _ = _pair(
            code,
            "def componentIdentity : Lean.Json := json% ",
            "def componentPlacement : Lean.Json := json% ",
        )
        if (
            not {"id", "parent", "name"}
            <= identity.keys()
            <= {"id", "parent", "name", "parameters"}
        ):
            raise ValueError("Invalid literal Component Identity fields")
        identifier, parent, name = (
            identity[key] for key in ("id", "parent", "name")
        )
    else:
        identifier, parent, name = _typed(code)
    if (
        not all(
            isinstance(key, str) and COMPONENT.fullmatch(key)
            for key in (identifier, parent)
        )
        or not isinstance(name, str)
        or not name.strip()
    ):
        raise ValueError("Invalid Component Identity")
    return identifier, parent
