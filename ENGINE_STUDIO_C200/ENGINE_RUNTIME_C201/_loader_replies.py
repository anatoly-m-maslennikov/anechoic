"""Correlate C211 replies against C201's already-admitted Project inputs."""

from pathlib import Path, PurePosixPath
from threading import Event, Thread
from typing import Literal

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._loader_ipc import (
    LoaderCancellation,
    LoaderExchangeUnknown,
    LoaderNotDispatched,
    exchange,
)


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

    @property
    def outcome_unknown(self) -> bool:
        return _outcome_unknown(self.error)


def _outcome_unknown(error: object) -> bool:
    if not isinstance(error, dict):
        return False
    if error.get("code") in (
        "start_outcome_unknown",
        "commit_outcome_unknown",
    ):
        return True
    additional = error.get("additional_errors")
    return isinstance(additional, list) and any(
        _outcome_unknown(item) for item in additional
    )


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


def _matches_batch(batch, binding, generation, previous=None):
    if not isinstance(batch, dict):
        return False
    roots = binding["anechoic_roots"]
    declaration = binding.get("project_declaration")
    coverage = list(roots) if declaration is None else [*roots, declaration]
    return batch == {
        "scope": binding["scope"],
        "watcher_id": binding["watcher_id"],
        "generation": generation,
        "previous_generation": previous,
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


def _stage(
    reply, binding, attempt, generation, writer, projection, *, previous=None
):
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
    if not _matches_batch(result["batch"], binding, generation, previous):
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


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class RawStart:
    previous_generation: str | None


def start_loaders(
    address: Path,
    binding: dict,
    attempt: str,
    generation: str,
    writer: str,
    *,
    projection: dict[str, str] | None = None,
    raw: RawStart | None = None,
) -> LoaderStart:
    """Synchronous exchange for the isolated resident staging diagnostic."""
    return _start_loaders(
        address, binding, attempt, generation, writer, projection, raw=raw
    )


def _start_loaders(
    address,
    binding,
    attempt,
    generation,
    writer,
    projection,
    *,
    cancellation=None,
    raw: RawStart | None = None,
):
    if raw is not None and (
        projection is not None
        or binding.get("project_declaration") is not None
    ):
        raise ValueError(
            "Raw C211 start cannot include projection or declaration coverage"
        )
    expected = {"project": binding, "attempt_id": attempt}
    call = {**expected, "foreground_generation": generation}
    if projection is not None:
        call["projection"] = projection
    if raw is not None:
        call["previous_generation"] = raw.previous_generation
    request = {
        "method": "start_loaders",
        "folder": binding["anechoic_folder"],
        "context": call,
    }
    try:
        reply = (
            exchange(address, request)
            if cancellation is None
            else exchange(address, request, cancellation=cancellation)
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
    return _start_reply(
        reply, expected, generation, writer, projection, raw=raw
    )


def _start_reply(reply, expected, generation, writer, projection, *, raw=None):
    """Correlate EP38; a wire refusal confirms neither registration nor effects."""
    binding, attempt = expected["project"], expected["attempt_id"]
    if set(reply) == {"error"}:
        error = _error(reply["error"], "start_outcome_unknown")
        if error["code"] != "invalid_input":
            return LoaderStart(None, None, {"code": "start_outcome_unknown"})
        return LoaderStart(None, None, error)
    if set(reply) != {"registration", "staging"}:
        return LoaderStart(None, None, {"code": "start_outcome_unknown"})
    observed = reply["registration"]
    registration = expected if observed == expected else None
    staging = reply["staging"]
    if registration is None:
        return LoaderStart(None, None, {"code": "start_outcome_unknown"})
    if (
        isinstance(staging, dict)
        and set(staging)
        == {
            "error",
            "warnings",
            "confirmed_effects",
        }
        and isinstance(staging["warnings"], list)
    ):
        return LoaderStart(
            registration,
            None,
            _error(staging["error"], "start_outcome_unknown"),
            _failed_effects(
                staging, attempt, writer, atomic=projection is not None
            ),
        )
    result = _stage(
        staging,
        binding,
        attempt,
        generation,
        writer,
        projection,
        previous=None if raw is None else raw.previous_generation,
    )
    if result is None:
        return LoaderStart(
            registration, None, {"code": "start_outcome_unknown"}
        )
    assert isinstance(staging, dict)
    return LoaderStart(
        registration, result, None, tuple(staging["confirmed_effects"])
    )


class LoaderStartObservation:
    """Watch the single EP38 exchange independently of C209 observation."""

    def __init__(
        self, address, binding, attempt, generation, writer, projection
    ):
        self._cancellation = LoaderCancellation()
        self.done = Event()
        self._reply: LoaderStart | None = None
        Thread(
            target=self._receive,
            args=(address, binding, attempt, generation, writer, projection),
            name="c201-ep38",
            daemon=True,
        ).start()

    def _receive(
        self, address, binding, attempt, generation, writer, projection
    ):
        try:
            self._reply = _start_loaders(
                address,
                binding,
                attempt,
                generation,
                writer,
                projection,
                cancellation=self._cancellation,
            )
        except Exception:
            self._reply = LoaderStart(
                None, None, {"code": "start_outcome_unknown"}
            )
        finally:
            self.done.set()

    @property
    def reply(self) -> LoaderStart | None:
        return self._reply if self.done.is_set() else None

    def close(self):
        self._cancellation.close()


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
