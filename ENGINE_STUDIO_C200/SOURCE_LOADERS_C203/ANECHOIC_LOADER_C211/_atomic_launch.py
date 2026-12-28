"""Decode the already-verified C217 program carried by private C211 startup."""

from enum import Enum

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._types import ProjectionBasis


class _Slot(Enum):
    PROJECT = "project_path"
    ATTEMPT = "attempt"
    GENERATION = "generation"
    MODEL = "model"
    ARTIFACT = "artifact"


def _parameter(value):
    if type(value) in (str, int, bool, type(None)):
        return value
    if (
        isinstance(value, dict)
        and set(value) == {"bind"}
        and isinstance(value["bind"], str)
    ):
        return _Slot(value["bind"])
    raise ValueError("Invalid C217 projection parameter in C211 startup")


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class AtomicProjectionGrant:
    model: str
    artifact: str
    statements: tuple

    @classmethod
    def decode(cls, raw):
        if (
            not isinstance(raw, dict)
            or set(raw) != {"model", "artifact", "statements"}
            or not all(
                isinstance(raw[k], str) and raw[k]
                for k in ("model", "artifact")
            )
            or not isinstance(raw["statements"], list)
            or not raw["statements"]
        ):
            raise ValueError("Malformed C217 projection grant in C211 startup")
        steps = []
        for step in raw["statements"]:
            if (
                not isinstance(step, dict)
                or set(step) != {"sql", "parameters"}
                or not isinstance(step["sql"], str)
                or not step["sql"].strip()
                or not isinstance(step["parameters"], list)
            ):
                raise ValueError(
                    "Malformed C217 projection statement in C211 startup"
                )
            steps.append(
                (step["sql"], tuple(map(_parameter, step["parameters"])))
            )
        if steps[-1][1] != (
            _Slot.GENERATION,
            _Slot.MODEL,
            _Slot.ARTIFACT,
            _Slot.ATTEMPT,
        ):
            raise ValueError("Missing C217 projection settlement slots")
        if {
            p for _, args in steps[:-1] for p in args if isinstance(p, _Slot)
        } != {_Slot.PROJECT}:
            raise ValueError("Invalid C217 projection body bindings")
        return cls(raw["model"], raw["artifact"], tuple(steps))

    @property
    def identity(self):
        return {"model": self.model, "artifact": self.artifact}

    def bind(self, project, request):
        basis = ProjectionBasis(
            request.scope,
            project.writer.database,
            project.writer.storage_id,
            project.server_instance,
            request.attempt_id,
            request.generation,
            self.model,
            self.artifact,
        )
        pins = {
            _Slot.PROJECT: project.admission.project_declaration,
            _Slot.ATTEMPT: basis.attempt,
            _Slot.GENERATION: basis.generation,
            _Slot.MODEL: basis.model,
            _Slot.ARTIFACT: basis.artifact,
        }
        return basis, tuple(
            (
                sql,
                tuple(pins[p] if isinstance(p, _Slot) else p for p in params),
            )
            for sql, params in self.statements
        )
