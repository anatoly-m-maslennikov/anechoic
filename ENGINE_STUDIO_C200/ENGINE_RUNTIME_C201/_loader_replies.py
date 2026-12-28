"""Correlate C211 replies against C201's already-admitted Project inputs."""

from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._loader_ipc import LoaderExchangeUnknown, LoaderNotDispatched, exchange


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class LoaderStart:
    registration: dict[str, object] | None
    stage: dict[str, object] | None
    error: dict[str, object] | None
    confirmed_effects: tuple[dict[str, object], ...] = ()
    not_dispatched: bool = False

    @property
    def registration_settlement(
        self,
    ) -> Literal["confirmed", "not_started", "unknown"]:
        if self.registration is not None:
            return "confirmed"
        return "not_started" if self.not_dispatched else "unknown"


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class LoaderStop:
    removal: dict[str, object] | None
    error: dict[str, object] | None


def _error(value, code: str) -> dict[str, object]:
    if (
        isinstance(value, dict)
        and isinstance(value.get("code"), str)
        and value["code"]
    ):
        return value
    return {"code": code}


def _covers(binding, path):
    if not isinstance(path, str):
        return False
    candidate = PurePosixPath(path)
    if (
        not candidate.is_absolute()
        or path != candidate.as_posix()
        or ".." in candidate.parts
    ):
        return False
    return path == binding.get("project_declaration") or any(
        candidate.is_relative_to(root) for root in binding["anechoic_roots"]
    )


def _matches_effects(binding, observed):
    if not isinstance(observed, list):
        return False
    for item in observed:
        if not isinstance(item, dict) or set(item) != {
            "kind",
            "path",
            "to_path",
        }:
            return False
        if not _covers(binding, item["path"]):
            return False
        if item["kind"] == "renamed":
            if not _covers(binding, item["to_path"]):
                return False
        elif (
            item["kind"] not in ("created", "changed", "removed")
            or item["to_path"] is not None
        ):
            return False
    return True


def _matches_batch(batch, binding, generation):
    if not isinstance(batch, dict):
        return False
    roots = binding["anechoic_roots"]
    declaration = binding.get("project_declaration")
    coverage = list(roots) if declaration is None else [*roots, declaration]
    return batch == {
        "scope": binding["scope"],
        "watcher_id": binding["watcher_id"],
        "generation": generation,
        "previous_generation": None,
        "phase": "foreground",
        "covered_paths": coverage,
        "observed_effects": batch.get("observed_effects"),
        "basis": None,
        "covered_since": None,
        "covered_through": None,
    } and _matches_effects(binding, batch.get("observed_effects"))


def _matches_commit(commit, writer, transaction):
    if not isinstance(commit, dict):
        return False
    token = commit.get("commit_id")
    return (
        isinstance(token, str)
        and bool(token)
        and commit
        == {
            "connection_id": writer,
            "transaction_id": transaction,
            "commit_id": token,
        }
    )


def _matches_committed(committed):
    return (
        isinstance(committed, dict)
        and set(committed) == {"format_issues"}
        and isinstance(committed["format_issues"], list)
        and all(isinstance(issue, str) for issue in committed["format_issues"])
    )


def _stage(reply, binding, attempt, generation, writer, projection):
    if not isinstance(reply, dict) or set(reply) != {
        "result",
        "warnings",
        "confirmed_effects",
    }:
        return None
    result, effects = reply["result"], reply["confirmed_effects"]
    fields = {"batch", "committed", "database_commit"}
    if projection is not None:
        fields.add("projection")
    if (
        not isinstance(result, dict)
        or set(result) != fields
        or result.get("projection") != projection
    ):
        return None
    if not isinstance(reply["warnings"], list) or not _matches_committed(
        result["committed"]
    ):
        return None
    if not _matches_batch(result["batch"], binding, generation):
        return None
    if not isinstance(effects, list) or len(effects) != 2:
        return None
    if (
        not _matches_commit(effects[0], writer, f"{attempt}/start")
        or not _matches_commit(effects[1], writer, f"{attempt}/stage")
        or effects[1] != result["database_commit"]
    ):
        return None
    return result


def _failed_effects(
    staging, attempt, writer, *, atomic
) -> tuple[dict[str, object], ...]:
    effects = staging.get("confirmed_effects")
    if not isinstance(effects, list) or len(effects) not in (1, 2):
        return ()
    error = staging.get("error")
    failed_after_stage = (
        atomic
        and isinstance(error, dict)
        and error.get("code") == "projection_failed"
    )
    if failed_after_stage and len(effects) != 2:
        return ()
    suffixes = ("start", "stage" if failed_after_stage else "failed")[
        : len(effects)
    ]
    if all(
        _matches_commit(effect, writer, f"{attempt}/{suffix}")
        for effect, suffix in zip(effects, suffixes, strict=True)
    ):
        return tuple(effects)
    return ()


def start_loaders(
    address: Path,
    binding: dict,
    attempt: str,
    generation: str,
    writer: str,
    *,
    projection: dict[str, str] | None = None,
) -> LoaderStart:
    expected = {"project": binding, "attempt_id": attempt}
    call = {**expected, "foreground_generation": generation}
    if projection is not None:
        call["projection"] = projection
    try:
        reply = exchange(
            address,
            {
                "method": "start_loaders",
                "folder": binding["anechoic_folder"],
                "context": call,
            },
        )
    except LoaderNotDispatched as error:
        return LoaderStart(
            None,
            None,
            {"code": "start_not_dispatched", "message": str(error)},
            not_dispatched=True,
        )
    except LoaderExchangeUnknown as error:
        return LoaderStart(
            None,
            None,
            {"code": "start_outcome_unknown", "message": str(error)},
        )
    if set(reply) == {"error"}:
        return LoaderStart(
            None, None, _error(reply["error"], "start_outcome_unknown")
        )
    if set(reply) != {"registration", "staging"}:
        return LoaderStart(None, None, {"code": "start_outcome_unknown"})
    observed = reply["registration"]
    registration = expected if observed == expected else None
    staging = reply["staging"]
    if isinstance(staging, dict) and set(staging) == {
        "error",
        "warnings",
        "confirmed_effects",
    }:
        return LoaderStart(
            registration,
            None,
            _error(staging["error"], "start_outcome_unknown"),
            _failed_effects(
                staging, attempt, writer, atomic=projection is not None
            )
            if registration is not None
            else (),
        )
    result = (
        None
        if registration is None
        else _stage(staging, binding, attempt, generation, writer, projection)
    )
    if result is None:
        return LoaderStart(
            registration, None, {"code": "start_outcome_unknown"}
        )
    assert isinstance(staging, dict)
    return LoaderStart(
        registration, result, None, tuple(staging["confirmed_effects"])
    )


def stop_loaders(
    address: Path, binding: dict, attempt: str, invocation: str
) -> LoaderStop:
    expected = {
        "project": binding,
        "registered_by": attempt,
        "invocation_id": invocation,
    }
    try:
        reply = exchange(
            address,
            {
                "method": "stop_loaders",
                "folder": binding["anechoic_folder"],
                "context": expected,
            },
        )
    except LoaderNotDispatched as error:
        return LoaderStop(
            None, {"code": "stop_not_dispatched", "message": str(error)}
        )
    except LoaderExchangeUnknown as error:
        return LoaderStop(
            None, {"code": "stop_outcome_unknown", "message": str(error)}
        )
    if reply == {"removal": expected}:
        return LoaderStop(expected, None)
    return LoaderStop(None, _error(reply.get("error"), "stop_outcome_unknown"))
