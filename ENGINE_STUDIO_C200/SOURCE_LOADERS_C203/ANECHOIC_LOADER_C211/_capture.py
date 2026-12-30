"""Adapt carrier parsing to the C211 watcher and File Adapter ports."""

from pathlib import Path

from ENGINE_STUDIO_C200.LIBRARIES.carrier_read__shared import (
    CarrierError,
    carrier_json_parts,
)

from ._raw_carrier import decode_raw_carrier
from ._types import (
    Capture,
    CapturedChange,
    IngestionIssue,
    Removed,
    StagedAtom,
)


def _parse(raw, path, *, raw_markdown):
    filename = path.rsplit("/", 1)[-1]
    try:
        if raw_markdown:
            carrier = decode_raw_carrier(raw)
            header, content = carrier.header, carrier.content
        else:
            header, content = carrier_json_parts(raw, Path(path))
    except CarrierError as err:
        return IngestionIssue(filename, path, err.code, str(err))
    return StagedAtom(filename, path, header, content)


def _capture_path(request, read_file, path, *, raw_markdown):
    try:
        raw = read_file(path)
    except (FileNotFoundError, NotADirectoryError):
        if request.phase != "continuous":
            raise
        return IngestionIssue(
            path.rsplit("/", 1)[-1],
            path,
            "CARRIER_VANISHED",
            "Observed file vanished before capture",
        )
    except (PermissionError, IsADirectoryError):
        if request.phase != "continuous":
            raise
        return IngestionIssue(
            path.rsplit("/", 1)[-1],
            path,
            "CARRIER_READ_FAILED",
            "Observed file could not be read",
        )
    return _parse(raw, path, raw_markdown=raw_markdown)


def capture_carriers(
    request, read_file, *, enumerated_roots=None, raw_markdown=False
):
    """Read only admitted event paths; do not infer full enumeration from the request."""
    changes = []
    for change in request.changes:
        if change.kind == "removed":
            carrier = Removed(change.path)
        else:
            path = change.to_path if change.kind == "renamed" else change.path
            carrier = _capture_path(
                request, read_file, path, raw_markdown=raw_markdown
            )
        changes.append(CapturedChange(change, carrier))
    return Capture(tuple(changes), enumerated_roots, raw_markdown=raw_markdown)
