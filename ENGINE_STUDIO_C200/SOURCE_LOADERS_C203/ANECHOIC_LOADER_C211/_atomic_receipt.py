"""Compose and correlate the reviewed C211 atomic load, without dispatching it."""

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._staging import atomic_stage_transaction
from ._types import (
    AtomicLoadReceipt,
    CommitReceipt,
    IngestionIssue,
    LoadError,
    LoadRequest,
    ProjectionBasis,
    Scope,
)

_COVERAGE_COLUMNS = [
    "attempt",
    "generation",
    "model",
    "artifact",
    "coverage_ok",
]


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class IssuedAtomicLoad:
    request: LoadRequest
    basis: ProjectionBasis
    connection_id: str
    transaction_id: str
    statements: tuple
    checked_index: int
    format_issues: tuple[str, ...]


def _matches_startup(phase: str, startup_id: str | None) -> bool:
    if phase == "foreground":
        return isinstance(startup_id, str) and bool(startup_id.strip())
    return startup_id is None


def require_projection_basis(
    request,
    writer,
    server_instance,
    basis,
    checked_projection,
    *,
    startup_id: str | None,
):
    if not _matches_startup(request.phase, startup_id):
        raise LoadError("invalid_input")
    if (
        not checked_projection
        or request.scope != basis.scope
        or Scope(writer.project, writer.runtime, writer.instance_id)
        != basis.scope
        or writer.database != basis.database
        or writer.storage_id != basis.storage_id
        or writer.mode != "RW"
        or server_instance != basis.server_instance
        or request.attempt_id != basis.attempt
        or request.generation != basis.generation
        or not basis.model.strip()
        or not basis.artifact.strip()
    ):
        raise LoadError("wrong_snapshot")


def issue_atomic_load(
    request,
    changes,
    writer,
    server_instance,
    basis,
    checked_projection,
    *,
    startup_id: str | None,
    checkpoint=None,
):
    """Apply only the projection program paired by the issuer to this attempt."""
    require_projection_basis(
        request,
        writer,
        server_instance,
        basis,
        checked_projection,
        startup_id=startup_id,
    )
    statements, checked_index = atomic_stage_transaction(
        request,
        changes,
        checked_projection,
        basis=basis,
        startup_id=startup_id,
        checkpoint=checkpoint,
    )
    paths = tuple(
        dict.fromkeys(
            item.carrier.filepath
            for item in changes
            if isinstance(item.carrier, IngestionIssue)
        )
    )
    return IssuedAtomicLoad(
        request,
        basis,
        writer.connection_id,
        f"{request.attempt_id}/stage",
        tuple((sql, tuple(parameters)) for sql, parameters in statements),
        checked_index,
        paths,
    )


def _native_commit(issued, reply):
    if (
        not isinstance(reply, dict)
        or reply.get("invocation_id") != issued.transaction_id
    ):
        raise LoadError("commit_outcome_unknown")
    outcome = reply.get("outcome")
    if not isinstance(outcome, dict):
        raise LoadError("commit_outcome_unknown")
    commit_id = outcome.get("commit_id")
    if (
        outcome.get("settlement") != "committed"
        or outcome.get("connection_id") != issued.connection_id
        or outcome.get("transaction_id") != issued.transaction_id
        or not isinstance(commit_id, str)
        or not commit_id.strip()
    ):
        raise LoadError("commit_outcome_unknown")
    return CommitReceipt(
        issued.connection_id, issued.transaction_id, commit_id
    )


def _covers(issued, results):
    if not isinstance(results, list) or len(results) != len(issued.statements):
        return False
    checked = results[issued.checked_index]
    if (
        not isinstance(checked, dict)
        or checked.get("column_names") != _COVERAGE_COLUMNS
    ):
        return False
    rows = checked.get("rows")
    if not isinstance(rows, list) or len(rows) != 1:
        return False
    row = rows[0]
    expected = issued.basis
    return (
        isinstance(row, list)
        and len(row) == 5
        and row[4] is True
        and row[:4]
        == [
            expected.attempt,
            expected.generation,
            expected.model,
            expected.artifact,
        ]
    )


def confirm_atomic_load(issued, reply):
    """A confirmed native write alone does not establish complete projection."""
    commit = _native_commit(issued, reply)
    if not _covers(issued, reply.get("results")):
        raise LoadError("projection_failed", confirmed_effects=(commit,))
    return AtomicLoadReceipt(
        issued.request, issued.basis, commit, issued.format_issues, (commit,)
    )
