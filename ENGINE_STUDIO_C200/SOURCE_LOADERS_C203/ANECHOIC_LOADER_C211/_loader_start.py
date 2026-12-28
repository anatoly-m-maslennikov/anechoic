"""Private C201 → C211 launch handoff over inherited stdin and stdout."""

import json
import os
import signal
import sys
from dataclasses import field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
)

from ._atomic_launch import AtomicProjectionGrant
from ._registration import AdmittedProject
from ._resident import ResidentLoader
from ._types import Scope, WatcherAdmission


class _Record(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", hide_input_in_errors=True
    )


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
    projection: dict[str, object] | None = None


class _Launch(_Record):
    launch_id: str
    watcher_id: str
    c202_socket: str
    server_instance: str
    projects: list[_Project]


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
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
    """Read one launch record and close fd 0, not just Python's stdin."""
    with os.fdopen(0, "rb") as stream:
        line = stream.readline()
    if not line.endswith(b"\n"):
        raise ValueError("Expected a complete C211 launch record")
    try:
        record = json.loads(
            line.decode("utf-8"), object_pairs_hook=_unique_fields
        )
        return _Launch.model_validate(record)
    except ValueError as error:
        raise ValueError("Malformed C211 launch record") from error


def _admit(launch: _Launch) -> tuple[AdmittedProject, ...]:
    """Decode all exact contexts and bind owner-issued grants before opening writers."""
    socket_path = Path(launch.c202_socket)
    if not socket_path.is_absolute() or "\x00" in launch.c202_socket:
        raise ValueError("C202 socket path must be absolute")
    if not all(
        value.strip()
        for value in (
            launch.launch_id,
            launch.watcher_id,
            launch.server_instance,
        )
    ):
        raise ValueError("Missing C211 launch correlation")

    projects = []
    for row in launch.projects:
        opening = AdmissionContext(**row.opening)
        statement = AdmissionContext(**row.statement)
        batch = BatchAdmissionContext(**row.batch)
        credential = _Credential(
            socket_path,
            opening.instance_id,
            "C209",
            row.credential.token,
            tuple(row.credential.operations),
        )
        adapter = C209Adapter(
            socket_path,
            opening,
            credential=credential,
            server_instance=launch.server_instance,
        )
        admission = WatcherAdmission(
            Scope(opening.project, opening.runtime, opening.instance_id),
            launch.watcher_id,
            tuple(row.roots),
            row.project_declaration,
        )
        projection = (
            None
            if row.projection is None
            else AtomicProjectionGrant.decode(row.projection)
        )
        if projection is not None and not admission.project_declaration:
            raise ValueError(
                "Atomic projection is missing the admitted Project Declaration"
            )
        projects.append(
            (row, admission, adapter, statement, batch, projection)
        )

    return tuple(
        AdmittedProject(
            row.folder,
            row.manifest,
            admission,
            launch.server_instance,
            adapter,
            adapter.open_write(f"{launch.launch_id}/writer/{index}"),
            statement,
            batch,
            projection,
            startup_id=launch.launch_id,
        )
        for index, (
            row,
            admission,
            adapter,
            statement,
            batch,
            projection,
        ) in enumerate(projects)
    )


def main() -> int:
    """Run the resident launch without logging input or exception details.

    Startup material contains bearer grants; failure reports only the startup
    step and exception type.
    """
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
            encoded = (json.dumps(ready, allow_nan=False) + "\n").encode(
                "utf-8"
            )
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
        print(
            f"C211 could not {step}: {type(error).__name__}", file=sys.stderr
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
