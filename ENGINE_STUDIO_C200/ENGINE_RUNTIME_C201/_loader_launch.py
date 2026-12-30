"""C201 launches one C211 with a private, single-use pipe handoff."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from .project_discovery import ProjectSelection

if TYPE_CHECKING:
    from ._live_admission import BoundProjectAdmission
    from .packaged_admission import _ResidentRetainedAdmission
    from .startup_grants import OwnerGrants

_LOADER_MODULE = (
    "ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_start"
)
_WRITER_SCOPE = (
    "project",
    "runtime",
    "instance_id",
    "database",
    "storage_id",
    "original_component",
)


class LoaderStartupError(RuntimeError):
    """The single C211 launch has not returned matching startup evidence."""


@dataclass(
    frozen=True,
    slots=True,
    config=ConfigDict(
        strict=True, extra="forbid", arbitrary_types_allowed=True
    ),
)
class LoaderChild:
    address: Path
    process: subprocess.Popen[bytes]
    writer_ids: tuple[str, ...]


class _ProjectionGrant(Protocol):
    @property
    def project(self) -> str: ...
    @property
    def runtime(self) -> str: ...
    @property
    def instance_id(self) -> str: ...
    @property
    def database(self) -> str: ...
    @property
    def storage_id(self) -> str: ...
    @property
    def server_instance(self) -> str: ...
    @property
    def declaration(self) -> str: ...

    def loader_grant(self) -> dict[str, object]: ...


def project_launch_row(
    selection: ProjectSelection,
    admission: BoundProjectAdmission | _ResidentRetainedAdmission,
    *,
    projection: _ProjectionGrant | None = None,
    checkpoint: OwnerGrants | None = None,
    probe_local_versions: bool = False,
) -> dict[str, object]:
    """Serialize already-issued startup inputs, not a Project or grant selector."""
    if (selection.root, selection.control, selection.declaration) != (
        admission.project_root,
        admission.control_root,
        admission.project_declaration,
    ):
        raise ValueError(
            "Loader launch Project differs from startup admission"
        )
    row: dict[str, object] = {
        "folder": str(selection.control),
        "manifest": selection.manifest_sha256,
        "roots": [str(selection.control)],
        "project_declaration": str(selection.declaration),
        "opening": asdict(admission.writer),
        "statement": asdict(admission.statement),
        "batch": asdict(admission.batch),
        "credential": {
            "token": admission.c209_bearer,
            "operations": [
                "open_database",
                "execute_query",
                "execute_query_batch",
            ],
        },
    }
    if checkpoint is not None:
        (read,) = checkpoint.statements
        if (
            projection is not None
            or checkpoint.opening.operation != "open_read"
            or read.operation != "read_sql"
            or any(
                getattr(port, key) != getattr(admission.writer, key)
                for port in (checkpoint.opening, read)
                for key in (*_WRITER_SCOPE, "target")
            )
            or checkpoint.opening.authority_ref == read.authority_ref
        ):
            raise ValueError(
                "Checkpoint read grant differs from the admitted C211 Project"
            )
        row["project_declaration"] = None
        row["checkpoint"] = {
            "prefix": selection.prefix,
            "opening": asdict(checkpoint.opening),
            "statement": asdict(read),
            "probe_local_versions": probe_local_versions,
        }
    if projection is not None:
        scope = admission.scope
        if (
            projection.project,
            projection.runtime,
            projection.instance_id,
            projection.database,
            projection.storage_id,
            projection.server_instance,
            projection.declaration,
        ) != (
            scope.project,
            scope.runtime,
            scope.instance_id,
            admission.writer.database,
            admission.writer.storage_id,
            admission.server_instance,
            str(selection.declaration),
        ):
            raise ValueError(
                "C217 projection differs from the admitted C211 launch Project"
            )
        row["projection"] = projection.loader_grant()
    return row


def _writer_id(writer, opening, invocation, *, mode="RW") -> str:
    if not isinstance(writer, dict):
        raise LoaderStartupError("Malformed C211 writer startup receipt")
    identity = writer.get("connection_id")
    expected = {key: opening[key] for key in _WRITER_SCOPE}
    if (
        not isinstance(identity, str)
        or not identity.strip()
        or writer
        != {
            **expected,
            "mode": mode,
            "invocation_id": invocation,
            "connection_id": identity,
        }
        or expected["original_component"] != "C211"
    ):
        raise LoaderStartupError(
            "C211 writer startup receipt differs from the admitted grant"
        )
    return identity


def verify_startup_receipt(roster, receipt) -> tuple[str, ...]:
    projects = roster["projects"]
    raw_projects = [
        (index, row["checkpoint"])
        for index, row in enumerate(projects)
        if row.get("checkpoint") is not None
    ]
    fields = {"launch_id", "watcher_id", "server_instance", "writers"}
    if raw_projects:
        fields.add("checkpoint_readers")
    if not isinstance(receipt, dict) or set(receipt) != fields:
        raise LoaderStartupError("Malformed C211 startup receipt")
    if any(
        receipt[key] != roster[key]
        for key in ("launch_id", "watcher_id", "server_instance")
    ):
        raise LoaderStartupError(
            "C211 startup receipt differs from the admitted launch"
        )
    writers = receipt["writers"]
    if not isinstance(writers, list) or len(writers) != len(projects):
        raise LoaderStartupError(
            "C211 writer startup roster does not match admission"
        )
    ids = tuple(
        _writer_id(
            writer, project["opening"], f"{roster['launch_id']}/writer/{index}"
        )
        for index, (writer, project) in enumerate(
            zip(writers, projects, strict=True)
        )
    )
    readers = receipt.get("checkpoint_readers", [])
    if not isinstance(readers, list) or len(readers) != len(raw_projects):
        raise LoaderStartupError(
            "C211 checkpoint reader roster does not match admission"
        )
    read_ids = tuple(
        _writer_id(
            reader,
            checkpoint["opening"],
            f"{roster['launch_id']}/checkpoint/{index}",
            mode="RO",
        )
        for reader, (index, checkpoint) in zip(
            readers, raw_projects, strict=True
        )
    )
    if len(ids + read_ids) != len(set(ids + read_ids)):
        raise LoaderStartupError(
            "C211 returned the same issued writer for multiple Projects"
        )
    return ids


def _startup_exchange(child: subprocess.Popen[bytes], payload: bytes):
    assert child.stdin is not None and child.stdout is not None
    try:
        with child.stdout as response:
            with child.stdin as request:
                request.write(payload)
            line = response.readline()
    except OSError as error:
        raise LoaderStartupError(
            "C211 did not complete its private startup exchange"
        ) from error
    if not line.endswith(b"\n"):
        raise LoaderStartupError(
            "C211 did not return a complete startup receipt"
        )
    try:
        return json.loads(line.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise LoaderStartupError(
            "C211 returned a malformed startup receipt"
        ) from error


@contextmanager
def launch_loader(address: Path, roster: dict) -> Iterator[LoaderChild]:
    """One child, one request/receipt pipe exchange, thereafter one endpoint socket."""
    if not address.is_absolute():
        raise ValueError("Expected the admitted absolute C211 socket path")
    payload = (json.dumps(roster, allow_nan=False) + "\n").encode("utf-8")
    child = subprocess.Popen(
        [sys.executable, "-B", "-m", _LOADER_MODULE],
        env={**os.environ, "ANECHOIC_C211_SOCKET": str(address)},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        receipt = _startup_exchange(child, payload)
        writer_ids = verify_startup_receipt(roster, receipt)
        if child.poll() is not None:
            raise LoaderStartupError("C211 exited during startup")
        yield LoaderChild(address, child, writer_ids)
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait()
