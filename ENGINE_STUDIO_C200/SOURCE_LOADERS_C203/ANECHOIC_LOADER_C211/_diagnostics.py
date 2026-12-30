"""One JSON record per owner event; never log payloads or exception text."""

import json
import re
import sys
from contextlib import suppress


def issue_code(code: str) -> str:
    if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", code):
        return code
    return "unclassified_error"


def emit(event: str, *, error: bool = False, **fields) -> None:
    record = json.dumps({"component": "C211", "event": event, **fields})
    # A closed diagnostics sink must not change the observed write outcome.
    with suppress(OSError, ValueError):
        print(record, file=sys.stderr if error else sys.stdout, flush=True)


def batch_event(request, event: str, *, error: bool = False, **fields) -> None:
    if request.registration is not None:
        fields.setdefault("registration", request.registration)
    emit(
        event,
        error=error,
        project=request.scope.project,
        runtime=request.scope.runtime,
        instance=request.scope.instance_id,
        watcher=request.watcher_id,
        attempt=request.attempt_id,
        phase=request.phase,
        predecessor=request.previous_generation,
        **fields,
    )
