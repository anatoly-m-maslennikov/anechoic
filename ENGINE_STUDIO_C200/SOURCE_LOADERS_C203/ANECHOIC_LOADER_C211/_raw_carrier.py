"""Decode captured carrier bytes without interpreting Atom fields or Markdown."""

import json
import re
from dataclasses import dataclass
from typing import Any

import yaml
from yaml.nodes import Node, ScalarNode

from ENGINE_STUDIO_C200.LIBRARIES._carrier_syntax import (
    CarrierError,
    UniqueSafeLoader,
    check_yaml_resources,
)

_DELIMITER = re.compile(r"^---(?:\r?\n|\Z)", re.MULTILINE)
_ASCII_WHITESPACE = " \t\n\r\v\f"
_JSON_TAGS = frozenset(
    f"tag:yaml.org,2002:{kind}"
    for kind in ("map", "seq", "str", "null", "bool", "int", "float")
)


class _JsonSafeLoader(UniqueSafeLoader):
    def construct_object(self, node: Node, deep: bool = False) -> Any:
        if node.tag not in _JSON_TAGS:
            raise CarrierError("YAML_INVALID", "YAML contains a non-JSON value")
        if (
            node.tag == "tag:yaml.org,2002:null"
            and isinstance(node, ScalarNode)
            and node.value not in ("", "~", "null", "Null", "NULL")
        ):
            raise CarrierError("YAML_INVALID", "Invalid YAML null value")
        return super().construct_object(node, deep=deep)


@dataclass(frozen=True)
class RawCarrier:
    header: dict[str, Any]
    content: str


def _decode_header(frontmatter: str) -> dict[str, Any]:
    try:
        check_yaml_resources(frontmatter)
        loader = _JsonSafeLoader(frontmatter)
        try:
            header = loader.get_single_data()
        finally:
            loader.dispose()
        if not isinstance(header, dict):
            raise CarrierError("YAML_INVALID", "Expected one YAML mapping")
        # Safe YAML still admits nonfinite floats and (with the Python loader)
        # escaped lone surrogates. Validate UTF-8 JSON without coercing values.
        json.dumps(header, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except CarrierError:
        raise
    except (yaml.YAMLError, IndexError, KeyError, TypeError, ValueError):
        raise CarrierError(
            "YAML_INVALID", "YAML header is not valid JSON-compatible YAML"
        ) from None
    return header


def decode_raw_carrier(raw: bytes) -> RawCarrier:
    """Return the header and exact Markdown, or raise a sanitized CarrierError."""
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CarrierError("CARRIER_INVALID", "Carrier is not valid UTF-8") from None

    opening = _DELIMITER.match(source)
    closing = _DELIMITER.search(source, opening.end()) if opening else None
    if opening is None or closing is None:
        raise CarrierError(
            "CARRIER_INVALID", "Expected opening and closing YAML delimiters"
        )
    frontmatter = source[opening.end() : closing.start()]
    content = source[closing.end() :]
    if not frontmatter.strip(_ASCII_WHITESPACE):
        raise CarrierError("YAML_INVALID", "YAML header is missing")
    if not content.strip(_ASCII_WHITESPACE):
        raise CarrierError("CARRIER_INVALID", "Markdown body is missing")
    return RawCarrier(_decode_header(frontmatter), content)
