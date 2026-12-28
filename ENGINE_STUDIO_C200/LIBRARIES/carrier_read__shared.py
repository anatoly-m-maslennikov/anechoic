"""Parse Carrier syntax and resolve its semantic alias view."""

import json
from dataclasses import field
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import ConfigDict, ValidatorFunctionWrapHandler, field_validator
from pydantic.dataclasses import dataclass

from ._carrier_compat import carrier_read_view
from ._carrier_syntax import CarrierError, parse_carrier_syntax
from ._markdown_content import content_lines, parse_content

__all__ = [
    "CarrierError",
    "ParsedCarrier",
    "carrier_json_parts",
    "parse_carrier",
    "validated_carrier_view",
]


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class ParsedCarrier:
    text: str
    frontmatter: str
    body: str
    metadata: dict[str, Any]
    _view: dict[str, Any] | None = field(
        default=None, compare=False, repr=False
    )

    @field_validator("metadata", "_view", mode="wrap")
    @classmethod
    def _preserve_metadata(
        cls,
        value: dict[str, Any] | None,
        validate: ValidatorFunctionWrapHandler,
    ) -> dict[str, Any] | None:
        validate(value)
        return value


def validated_carrier_view(metadata: dict[str, Any]) -> dict[str, Any]:
    try:
        return carrier_read_view(metadata)
    except ValueError as error:
        raise CarrierError("CARRIER_ALIAS_CONFLICT", str(error)) from error
    except RuntimeError as error:
        raise CarrierError(
            "CARRIER_INVALID", "Unreadable UTF-8 or malformed frontmatter."
        ) from error


def _json_carrier_value(value):
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError("Not a JSON carrier value")


def carrier_json_parts(raw: bytes, path: Path) -> tuple[dict, dict[str, str]]:
    """Parse authored headers and sections without a Project Model or loader."""
    try:
        _, _, body, header = parse_carrier_syntax(raw, path)
        lines = content_lines(body)
        content = {}
        for record in parse_content(body, tolerate_duplicate_siblings=True):
            if len(record["property_path"]) != 1:
                continue
            heading = record["heading"]
            if heading in content:
                raise CarrierError(
                    "CARRIER_INVALID", "Repeated authored section heading."
                )
            content[heading] = "".join(
                lines[record["_body_start_line"] : record["_end_line"]]
            ).strip("\n")
        return json.loads(
            json.dumps(header, default=_json_carrier_value, allow_nan=False)
        ), content
    except CarrierError:
        raise
    except (TypeError, ValueError) as error:
        raise CarrierError(
            "CARRIER_INVALID",
            "Carrier values cannot be represented in staging JSON.",
        ) from error


def parse_carrier(raw: bytes, path: Path) -> ParsedCarrier:
    text, frontmatter, body, metadata = parse_carrier_syntax(raw, path)
    return ParsedCarrier(
        text, frontmatter, body, metadata, validated_carrier_view(metadata)
    )
