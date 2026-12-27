"""Private C201 → C211 launch handoff over inherited stdin and stdout."""

import json
import os
import signal
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
)

from ._registration import AdmittedProject
from ._resident import ResidentLoader
from ._types import Scope, WatcherAdmission


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class _CredentialGrant(_Record):
    token: str
    operations: list[str]


class _Project(_Record):
    folder: str
    manifest: str
    roots: list[str]
    project_declaration: str | None
    opening: dict[str, str]
    statement: dict[str, str]
    batch: dict[str, str]
    credential: _CredentialGrant


class _Launch(_Record):
    launch_id: str
    watcher_id: str
    c202_socket: str
    server_instance: str
    projects: list[_Project]


@dataclass(frozen=True, slots=True)
class _Credential:
    socket_path: Path
    instance_id: str
    component: Literal["C209"]
    token: str = field(repr=False)
    operations: tuple[str, ...]


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate field in C211 launch record")
    return record


def _read_launch() -> _Launch:
    # Own the actual descriptor; closing Python's sys.stdin can leave fd 0 open.
    with os.fdopen(0, "rb") as stream:
        line = stream.readline()
    if not line.endswith(b"\n"):
        raise ValueError("Expected a complete C211 launch record")
    try:
        record = json.loads(line.decode("utf-8"), object_pairs_hook=_unique_fields)
        return _Launch.model_validate(record)
    except ValueError as error:
        raise ValueError("Malformed C211 launch record") from error


def _admit(launch: _Launch) -> tuple[AdmittedProject, ...]:
    socket_path = Path(launch.c202_socket)
    if not socket_path.is_absolute() or "\x00" in launch.c202_socket:
        raise ValueError("C202 socket path must be absolute")
    if not all(
        value.strip() for value in (launch.launch_id, launch.watcher_id, launch.server_instance)
    ):
        raise ValueError("Missing C211 launch correlation")

    # Decode every exact context and bind its owner-issued credential before opening any writer.
    projects = []
    for row in launch.projects:
        opening = AdmissionContext(**row.opening)
        statement = AdmissionContext(**row.statement)
        batch = BatchAdmissionContext(**row.batch)
        credential = _Credential(
            socket_path, opening.instance_id, "C209", row.credential.token,
            tuple(row.credential.operations),
        )
        adapter = C209Adapter(
            socket_path, opening, credential=credential, server_instance=launch.server_instance,
        )
        admission = WatcherAdmission(
            Scope(opening.project, opening.runtime, opening.instance_id),
            launch.watcher_id, tuple(row.roots), row.project_declaration,
        )
        projects.append((row, admission, adapter, statement, batch))

    return tuple(
        AdmittedProject(
            row.folder, row.manifest, admission, launch.server_instance, adapter,
            adapter.open_write(f"{launch.launch_id}/writer/{index}"), statement, batch,
        )
        for index, (row, admission, adapter, statement, batch) in enumerate(projects)
    )


def main() -> int:
    step = "read launch"
    try:
        launch = _read_launch()
        step = "admit Projects"
        admitted = _admit(launch)
        step = "run resident"
        resident = ResidentLoader(launch.watcher_id, admitted)
        stopping = confirmed = False

        def shutdown(_signum, _frame):
            nonlocal stopping
            if not stopping:
                stopping = True
                resident.request_shutdown()

        def confirm_started():
            nonlocal confirmed
            if stopping:
                return
            ready = {
                "launch_id": launch.launch_id,
                "watcher_id": launch.watcher_id,
                "server_instance": launch.server_instance,
                "writers": [project.writer.receipt() for project in admitted],
            }
            encoded = (json.dumps(ready, allow_nan=False) + "\n").encode("utf-8")
            if not stopping:
                with os.fdopen(1, "wb") as stream:
                    stream.write(encoded)
                confirmed = True

        signal.signal(signal.SIGTERM, shutdown)
        signal.signal(signal.SIGINT, shutdown)
        resident.run(confirm_started)
        if not confirmed:
            raise RuntimeError("C211 stopped before confirming startup")
    except Exception as error:
        # Startup material includes bearer grants. Never log input or exception details.
        print(f"C211 could not {step}: {type(error).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
