"""C217's independently admitted raw-stage publication write path."""

import json
import re
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import PurePosixPath
from threading import Lock

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
    DatabaseCallError,
    DatabaseNotDispatched,
    DatabaseOutcomeUnknown,
)

_OPERATION = "publish_atoms_and_relations"
_EXISTING = (
    "SELECT EXISTS (SELECT 1 FROM atom_processor.ops_publication_commits WHERE database_id=? "
    "AND (invocation_id=? OR (project_id=? AND settlement IN ('issued','dispatching')))) AS existing;"
)
_RESERVE = (
    "INSERT INTO atom_processor.ops_publication_commits "
    "(project_id,database_id,publication_basis_sha256,generation_no,predecessor_no,"
    "runtime_id,instance_id,writer_binding,invocation_id,transaction_id,settlement) "
    "SELECT ?,?,?,?,?,?,?,?,?,?,'issued' WHERE NOT EXISTS (SELECT 1 FROM atom_processor.ops_publication_commits "
    "WHERE project_id=? AND database_id=? AND (settlement IN ('issued','dispatching') "
    "OR (settlement='committed' AND publication_basis_sha256<>?))) "
    "AND (SELECT max(generation_no) FROM atom_processor.ops_publication_commits "
    "WHERE project_id=? AND database_id=? AND publication_basis_sha256=? AND settlement='committed') "
    "IS NOT DISTINCT FROM ?::UBIGINT RETURNING invocation_id,settlement;"
)
_INTENT = (
    "WHERE project_id=? AND database_id=? AND publication_basis_sha256=? AND generation_no=? "
    "AND predecessor_no IS NOT DISTINCT FROM ?::UBIGINT AND runtime_id=? AND instance_id=? "
    "AND writer_binding=? AND invocation_id=? AND transaction_id=? "
)
_CLAIM = (
    "UPDATE atom_processor.ops_publication_commits SET settlement='dispatching' "  # noqa: S608 - fixed intent predicate
    + _INTENT
    + "AND settlement='issued' RETURNING invocation_id,settlement;"
)
_ABORT = (
    "UPDATE atom_processor.ops_publication_commits SET settlement='aborted' "  # noqa: S608 - fixed intent predicate
    + _INTENT
    + "AND settlement='dispatching' RETURNING invocation_id,settlement;"
)


@dataclass(frozen=True, slots=True)
class Request:
    project: str
    database: str
    runtime: str
    instance: str
    publication_basis: str
    invocation: str
    target: int
    predecessor: int | None
    stage_attempt: str
    stage_generation: str
    declaration_path: str

    def __post_init__(self):
        text = (
            self.project,
            self.database,
            self.runtime,
            self.instance,
            self.invocation,
            self.stage_attempt,
            self.stage_generation,
            self.declaration_path,
        )
        if not all(
            isinstance(value, str) and value.strip() and "\0" not in value
            for value in text
        ):
            raise ValueError("Missing raw publication identity")
        path = PurePosixPath(self.declaration_path)
        if (
            not path.is_absolute()
            or str(path) != self.declaration_path
            or ".." in path.parts
        ):
            raise ValueError(
                "Expected an admitted absolute Project Declaration path"
            )
        if not re.fullmatch(r"[0-9a-f]{64}", self.publication_basis):
            raise ValueError("Invalid raw publication basis")
        if (
            type(self.target) is not int
            or self.target < 1
            or (
                self.predecessor is not None
                and (
                    type(self.predecessor) is not int
                    or not 0 < self.predecessor < self.target
                )
            )
        ):
            raise ValueError("Invalid raw publication cursor")

    @property
    def transaction(self) -> str:
        return self.invocation + "/publication"

    def bindings(self, writer: str) -> dict:
        return {
            "project": self.project,
            "database": self.database,
            "publication_basis": self.publication_basis,
            "runtime": self.runtime,
            "instance": self.instance,
            "writer": writer,
            "invocation": self.invocation,
            "transaction": self.transaction,
            "target": self.target,
            "predecessor": self.predecessor,
            "stage_attempt": self.stage_attempt,
            "stage_generation": self.stage_generation,
            "declaration_path": self.declaration_path,
        }


def _bind(artifact: bytes, expected_sha256: str, values: dict):
    if sha256(artifact).hexdigest() != expected_sha256:
        raise ValueError("Unpinned C217 publication artifact")
    try:
        program = json.loads(artifact)
    except (UnicodeError, ValueError) as error:
        raise ValueError("Invalid C217 publication artifact") from error
    rows = program.get("statements") if isinstance(program, dict) else None
    if not isinstance(rows, list) or not rows or program.get("version") != 1:
        raise ValueError("Invalid C217 publication artifact")
    used = set()
    bound = []
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"sql", "parameters"}
            or not isinstance(row["sql"], str)
            or not isinstance(row["parameters"], list)
        ):
            raise ValueError("Invalid C217 artifact statement")
        params = []
        for value in row["parameters"]:
            if isinstance(value, dict):
                key = value.get("bind")
                if (
                    set(value) != {"bind"}
                    or not isinstance(key, str)
                    or key not in values
                ):
                    raise ValueError("Unknown C217 artifact binding")
                params.append(values[key])
                used.add(key)
            else:
                params.append(value)
        bound.append((row["sql"], params))
    if used != values.keys():
        raise ValueError("Incomplete C217 artifact bindings")
    return bound


@dataclass(frozen=True, slots=True)
class PublicationReceipt:
    request: Request
    connection_id: str
    transaction_id: str
    commit_id: str


@dataclass(frozen=True, slots=True)
class JournalReader:
    adapter: C209Adapter
    connection: Connection
    grant: AdmissionContext

    def verify(self, writer: Connection) -> None:
        fields = (
            "project",
            "database",
            "runtime",
            "instance_id",
            "storage_id",
            "original_component",
        )
        if (
            self.grant.operation != "read_sql"
            or any(
                getattr(self.connection, key) != getattr(writer, key)
                for key in fields
            )
            or any(
                getattr(self.grant, key) != getattr(writer, key)
                for key in fields
            )
        ):
            raise ValueError(
                "C217 journal reader is not bound to the issued writer"
            )

    def read(self, invocation, sql, parameters=()):
        return self.adapter.read_sql(
            self.connection,
            invocation,
            sql,
            parameters,
            context=self.grant,
        )

    def require_unissued(self, request: Request) -> None:
        reply = self.read(
            request.invocation + "/check",
            _EXISTING,
            [request.database, request.invocation, request.project],
        )
        data = reply.get("data") if isinstance(reply, dict) else None
        rows = data.get("rows") if isinstance(data, dict) else None
        if (
            not isinstance(rows, list)
            or len(rows) != 1
            or not isinstance(rows[0], list)
            or len(rows[0]) != 1
            or rows[0][0] is not False
        ):
            raise DatabaseOutcomeUnknown(
                "Existing or unverifiable C217 publication intent; no replay"
            )


@dataclass(frozen=True, slots=True)
class Writer:
    adapter: C209Adapter
    connection: Connection
    batch: BatchAdmissionContext
    journal: JournalReader
    _slot: Lock = field(
        default_factory=Lock, init=False, repr=False, compare=False
    )

    def verify(self, request: Request) -> None:
        binding = (
            request.project,
            request.runtime,
            request.instance,
            request.database,
        )
        if (
            binding
            != (
                self.connection.project,
                self.connection.runtime,
                self.connection.instance_id,
                self.connection.database,
            )
            or binding
            != (
                self.batch.project,
                self.batch.runtime,
                self.batch.instance_id,
                self.batch.database,
            )
            or self.connection.original_component != "C217"
            or self.batch.original_component != "C217"
            or self.batch.operation != _OPERATION
            or self.connection.storage_id != self.batch.storage_id
        ):
            raise ValueError(
                "Raw publication requires its independently issued C217 writer"
            )
        if (
            self.adapter._server_instance
            != self.journal.adapter._server_instance
        ):
            raise ValueError(
                "C217 publication ports belong to different servers"
            )
        self.journal.verify(self.connection)
        self.adapter._check_handle(self.connection, "RW")
        self.adapter._execute_batch_context(self.batch)

    def write(self, transaction, statements, fields, row) -> str:
        reply = self.adapter.write_sql(
            self.connection,
            transaction,
            transaction,
            statements=statements,
            batch_context=self.batch,
        )
        return _confirm(
            reply,
            self.connection.connection_id,
            transaction,
            len(statements),
            fields,
            row,
        )


def _confirm(reply, writer, transaction, statement_count, fields, row):
    outcome = reply.get("outcome") if isinstance(reply, dict) else None
    results = reply.get("results") if isinstance(reply, dict) else None
    if (
        not isinstance(outcome, dict)
        or reply.get("invocation_id") != transaction
        or outcome.get("settlement") != "committed"
        or outcome.get("transaction_id") != transaction
        or outcome.get("connection_id") != writer
        or not isinstance(outcome.get("commit_id"), str)
        or not outcome["commit_id"].strip()
        or not isinstance(results, list)
        or len(results) != statement_count
        or not isinstance(results[-1], dict)
        or results[-1].get("column_names") != fields
        or results[-1].get("rows") != [row]
        or any(
            type(seen) is not type(expected)
            for seen, expected in zip(results[-1]["rows"][0], row, strict=True)
        )
    ):
        raise DatabaseOutcomeUnknown(
            "C217 native settlement or claimed effect did not match"
        )
    return outcome["commit_id"]


def publish_once(
    writer: Writer,
    request: Request,
    artifact: bytes,
    artifact_sha256: str,
    *,
    guards=(),
) -> PublicationReceipt:
    """One serial owner invocation. A native failure never authorizes replay.

    Each retry/restart would have to insert a new intent. The durable unique
    invocation constraint and unresolved-scope guard forbid redispatch of an
    existing intent. Only the current, just-confirmed claim permits the send.
    """
    with writer._slot:
        return _publish_locked(
            writer, request, artifact, artifact_sha256, guards
        )


def _publish_locked(writer, request, artifact, artifact_sha256, guards):
    writer.verify(request)
    conn_id = writer.connection.connection_id
    statements = [
        *guards,
        *_bind(artifact, artifact_sha256, request.bindings(conn_id)),
    ]
    scope = [request.project, request.database]
    identity = [
        *scope,
        request.publication_basis,
        request.target,
        request.predecessor,
        request.runtime,
        request.instance,
        conn_id,
        request.invocation,
        request.transaction,
    ]
    writer.journal.require_unissued(request)
    writer.write(
        request.invocation + "/reserve",
        [
            (
                _RESERVE,
                [
                    *identity,
                    *scope,
                    request.publication_basis,
                    *scope,
                    request.publication_basis,
                    request.predecessor,
                ],
            )
        ],
        ["invocation_id", "settlement"],
        [request.invocation, "issued"],
    )
    writer.write(
        request.invocation + "/claim",
        [(_CLAIM, identity)],
        ["invocation_id", "settlement"],
        [request.invocation, "dispatching"],
    )
    try:
        commit = writer.write(
            request.transaction,
            statements,
            ["published", "generation_no"],
            [True, request.target],
        )
    except (DatabaseCallError, DatabaseNotDispatched) as error:
        if isinstance(error, DatabaseNotDispatched) or _proves_abort(
            error, request, conn_id
        ):
            writer.write(
                request.invocation + "/abort",
                [(_ABORT, identity)],
                ["invocation_id", "settlement"],
                [request.invocation, "aborted"],
            )
        raise
    return PublicationReceipt(request, conn_id, request.transaction, commit)


def _proves_abort(error, request, conn_id):
    details = error.reply["error"]
    return (
        error.code == "transaction_aborted"
        and error.invocation_id == request.transaction
        and details.get("transaction_id") == request.transaction
        and details.get("connection_id") == conn_id
    )
