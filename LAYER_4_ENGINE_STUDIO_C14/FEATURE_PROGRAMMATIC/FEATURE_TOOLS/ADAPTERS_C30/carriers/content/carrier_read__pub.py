"""Temporary compatibility exports for legacy carrier readers."""

from ENGINE_STUDIO_C200.LIBRARIES.carrier_read__shared import (
    CarrierError,
    ParsedCarrier,
    parse_carrier,
    validated_carrier_view,
)

__all__ = [
    "CarrierError",
    "ParsedCarrier",
    "parse_carrier",
    "validated_carrier_view",
]
