"""Adapt carrier parsing to the C211 watcher and File Adapter ports."""

from pathlib import Path

from ENGINE_STUDIO_C200.LIBRARIES.carrier_read__shared import (
    CarrierError,
    carrier_json_parts,
)

from ._types import (
    Capture,
    CapturedChange,
    IngestionIssue,
    Removed,
    StagedAtom,
)


def _parse(raw, path):
    filename = path.rsplit("/", 1)[-1]
    try:
        header, content = carrier_json_parts(raw, Path(path))
    except CarrierError as err:
        return IngestionIssue(filename, path, err.code, str(err))
    return StagedAtom(filename, path, header, content)


def capture_carriers(request, read_file, *, enumerated_roots=None):
    """Read only admitted event paths; do not infer full enumeration from the request."""
    changes = []
    for change in request.changes:
        if change.kind == "removed":
            carrier = Removed(change.path)
        else:
            path = change.to_path if change.kind == "renamed" else change.path
            carrier = _parse(read_file(path), path)
        changes.append(CapturedChange(change, carrier))
    return Capture(tuple(changes), enumerated_roots)
