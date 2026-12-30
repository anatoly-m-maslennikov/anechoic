"""C217's durable generation selection; watcher notifications are not authority."""

import json
import re
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import PurePosixPath
from threading import Lock
from uuid import uuid4

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    DatabaseOutcomeUnknown,
)

from ..PROJECT_MODEL_C213.projection_artifacts.projection_layout__shared import (
    CheckedRawPublicationProgram,
)
from ._raw_publication import PublicationReceipt, Request, Writer, publish_once

_SELECTION = """
WITH scope AS (SELECT ?::VARCHAR AS project_id, ?::VARCHAR AS database_id,
                      ?::VARCHAR AS basis, ?::VARCHAR AS attempt, ?::VARCHAR AS generation),
journal AS (
    SELECT max(generation_no) FILTER (WHERE settlement='committed'
                    AND publication_basis_sha256=s.basis) AS cursor,
           count(*) FILTER (WHERE settlement IN ('issued','dispatching')) AS unresolved,
           count(*) FILTER (WHERE settlement='committed'
                    AND publication_basis_sha256<>s.basis) AS foreign_basis
      FROM atom_processor.ops_publication_commits j, scope s
      WHERE j.project_id=s.project_id AND j.database_id=s.database_id
), foreground AS (
    SELECT generation_no FROM anechoic_loader.stg_ops_load_attempts a, scope s
      WHERE a.attempt_id=s.attempt AND a.generation=s.generation AND a.status='done' AND a.retained
), candidate AS (
    SELECT a.attempt_id,a.generation,a.generation_no
      FROM anechoic_loader.stg_ops_load_attempts a, scope s, journal j
      WHERE a.status='done' AND a.retained
        AND ((j.cursor IS NULL AND a.generation_no=(SELECT generation_no FROM foreground))
          OR (j.cursor IS NOT NULL AND a.generation_no>j.cursor AND
              (s.attempt IS NULL OR a.generation_no<=(SELECT generation_no FROM foreground))))
      ORDER BY a.generation_no LIMIT 1
)
SELECT j.cursor,j.unresolved,j.foreign_basis,(SELECT generation_no FROM foreground),
       (SELECT attempt_id FROM candidate),(SELECT generation FROM candidate),
       (SELECT generation_no FROM candidate) FROM journal j;
"""
_MARKER = """
SELECT EXISTS (SELECT 1 FROM atom_processor.ops_publication_commits
 WHERE project_id=? AND database_id=? AND publication_basis_sha256=? AND generation_no=?
   AND predecessor_no IS NOT DISTINCT FROM ?::UBIGINT AND runtime_id=? AND instance_id=?
   AND writer_binding=? AND invocation_id=? AND transaction_id=? AND settlement='committed');
"""


@dataclass(frozen=True, slots=True)
class ForegroundTarget:
    attempt: str
    generation: str

    def __post_init__(self):
        if not self.attempt.strip() or not self.generation.strip():
            raise ValueError("Missing confirmed foreground selection")


def _absolute(value):
    path = PurePosixPath(value)
    if (
        not path.is_absolute()
        or str(path) != value
        or ".." in path.parts
        or "\0" in value
    ):
        raise ValueError("Expected a normalized admitted C217 path")
    return path


@dataclass(frozen=True, slots=True)
class Lane:
    """One C217 owner bound to a verified installed model and owner grants."""

    writer: Writer
    program: CheckedRawPublicationProgram
    project_root: str
    declaration: str
    declaration_sha256: str
    guards: tuple
    _serial: Lock = field(
        default_factory=Lock, init=False, repr=False, compare=False
    )

    def __post_init__(self):
        root, declaration = (
            _absolute(self.project_root),
            _absolute(self.declaration),
        )
        if (
            declaration == root
            or not declaration.is_relative_to(root)
            or not re.fullmatch(r"[0-9a-f]{64}", self.declaration_sha256)
        ):
            raise ValueError(
                "C217 declaration differs from the admitted project root"
            )
        if not self.guards:
            raise ValueError(
                "C217 publication needs the admitted installed basis guards"
            )
        self.writer.journal.verify(self.writer.connection)
        if (
            self.writer.adapter._server_instance
            != self.writer.journal.adapter._server_instance
        ):
            raise ValueError(
                "C217 publication ports belong to different servers"
            )

    @property
    def basis(self) -> str:
        parts = (
            "c217-publication/v1",
            self.project_root,
            self.declaration,
            self.declaration_sha256,
            self.program.model_digest,
            self.program.layout_digest,
        )
        return sha256(
            json.dumps(
                parts, ensure_ascii=False, separators=(",", ":")
            ).encode()
        ).hexdigest()

    def _observe(self, foreground):
        conn = self.writer.connection
        reply = self.writer.journal.read(
            uuid4().hex + "/next",
            _SELECTION,
            [
                conn.project,
                conn.database,
                self.basis,
                foreground.attempt if foreground else None,
                foreground.generation if foreground else None,
            ],
        )
        try:
            (
                (
                    cursor,
                    unresolved,
                    foreign,
                    target,
                    attempt,
                    generation,
                    number,
                ),
            ) = reply["data"]["rows"]
        except (KeyError, TypeError, ValueError) as error:
            raise DatabaseOutcomeUnknown(
                "Invalid C217 publication cursor evidence"
            ) from error
        if type(unresolved) is not int or unresolved != 0:
            raise DatabaseOutcomeUnknown(
                "Unresolved C217 publication blocks this project"
            )
        if type(foreign) is not int or foreign != 0:
            raise ValueError(
                "C217 installed publication basis differs from its durable cursor"
            )
        if foreground is not None and (type(target) is not int or target < 1):
            raise ValueError(
                "Exact C217 foreground generation is not retained"
            )
        if attempt is None and number is None and generation is None:
            return target, None
        if (
            type(number) is not int
            or not isinstance(attempt, str)
            or not isinstance(generation, str)
        ):
            raise DatabaseOutcomeUnknown(
                "Incomplete C217 candidate generation evidence"
            )
        if cursor is not None and (
            type(cursor) is not int or number != cursor + 1
        ):
            raise ValueError("C217 cannot skip a durable staging generation")
        request = Request(
            conn.project,
            conn.database,
            conn.runtime,
            conn.instance_id,
            self.basis,
            uuid4().hex,
            number,
            cursor,
            attempt,
            generation,
            self.declaration,
        )
        return target, request

    def _publish(self, request):
        return publish_once(
            self.writer,
            request,
            self.program.payload,
            self.program.payload_digest,
            guards=self.guards,
        )

    def through(self, foreground: ForegroundTarget) -> PublicationReceipt:
        """Return only the new receipt for the exactly issued foreground target."""
        with self._serial:
            observed = None
            while True:
                target, request = self._observe(foreground)
                if request is None or (
                    observed is not None and request.predecessor != observed
                ):
                    raise ValueError(
                        "C217 exact foreground cannot be confirmed by this owner"
                    )
                result = self._publish(request)
                if request.target == target:
                    if (request.stage_attempt, request.stage_generation) != (
                        foreground.attempt,
                        foreground.generation,
                    ):
                        raise DatabaseOutcomeUnknown(
                            "C217 receipt differs from the foreground target"
                        )
                    return result
                observed = request.target

    def advance(self) -> PublicationReceipt | None:
        """Consume at most one later durable generation, independent of events."""
        with self._serial:
            _, request = self._observe(None)
            return None if request is None else self._publish(request)

    def marker_confirmed(self, receipt: PublicationReceipt) -> bool:
        """Verify a returned receipt against the exact marker, never issue from a row."""
        request = receipt.request
        conn = self.writer.connection
        if (
            request.publication_basis,
            request.project,
            request.database,
            request.runtime,
            request.instance,
            request.declaration_path,
            receipt.connection_id,
            receipt.transaction_id,
        ) != (
            self.basis,
            conn.project,
            conn.database,
            conn.runtime,
            conn.instance_id,
            self.declaration,
            conn.connection_id,
            request.transaction,
        ) or not receipt.commit_id.strip():
            return False
        reply = self.writer.journal.read(
            uuid4().hex + "/marker",
            _MARKER,
            [
                request.project,
                request.database,
                self.basis,
                request.target,
                request.predecessor,
                request.runtime,
                request.instance,
                receipt.connection_id,
                request.invocation,
                receipt.transaction_id,
            ],
        )
        try:
            ((matched,),) = reply["data"]["rows"]
        except (KeyError, TypeError, ValueError):
            return False
        return matched is True
