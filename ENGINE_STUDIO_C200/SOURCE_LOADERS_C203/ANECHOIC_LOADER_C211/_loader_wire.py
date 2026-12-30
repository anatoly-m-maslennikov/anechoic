"""Lower C211's existing start/stop replies to the C203 wire declarations."""

from dataclasses import asdict

from ._loader_endpoints import (
    AtomicStartExpectation,
    LoaderEndpoints,
    RawStartExpectation,
    RemovalEvidence,
    StartExpectation,
    project_binding,
)
from ._registration import ForegroundStart, RegisteredProject
from ._types import AtomicLoadReceipt, LoadError, ProjectBinding, Scope


def _record(value, *fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError("Loader record does not match the declared fields")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Expected a nonempty loader correlation field")
    return value


def _binding(raw):
    record = _record(
        raw,
        "scope",
        "anechoic_folder",
        "manifest",
        "database",
        "storage_id",
        "server_instance",
        "watcher_id",
        "anechoic_roots",
        "project_declaration",
    )
    scope = _record(record["scope"], "project", "runtime", "instance_id")
    roots = record["anechoic_roots"]
    if not isinstance(roots, list):
        raise ValueError("Loader roots must be an ordered list")
    declaration = record["project_declaration"]
    return ProjectBinding(
        Scope(
            _text(scope["project"]),
            _text(scope["runtime"]),
            _text(scope["instance_id"]),
        ),
        _text(record["anechoic_folder"]),
        _text(record["manifest"]),
        _text(record["database"]),
        _text(record["storage_id"]),
        _text(record["server_instance"]),
        _text(record["watcher_id"]),
        tuple(_text(root) for root in roots),
        None if declaration is None else _text(declaration),
    )


def _failure(error: LoadError):
    return {
        "code": error.code,
        "trace": error.trace,
        "additional_errors": [
            _failure(other) for other in error.additional_errors
        ],
    }


def _registration(registration: RegisteredProject) -> dict[str, object]:
    return {
        "project": asdict(project_binding(registration.project)),
        "attempt_id": registration.attempt_id,
    }


def _foreground(start: ForegroundStart) -> dict[str, object]:
    registration, reply = start.registration, start.staging
    staging: dict[str, object] = {
        "confirmed_effects": [
            asdict(effect) for effect in reply.confirmed_effects
        ],
        "warnings": list(reply.warnings),
    }
    if reply.error is not None:
        staging["error"] = _failure(reply.error)
    else:
        commit = reply.result
        if commit is None:
            raise RuntimeError("First staging reply has no terminal outcome")
        batch = commit.request
        staging["result"] = {
            "batch": {
                "scope": asdict(batch.scope),
                "watcher_id": batch.watcher_id,
                "generation": batch.generation,
                "previous_generation": batch.previous_generation,
                "phase": batch.phase,
                "covered_paths": list(batch.covered_paths),
                "observed_effects": [
                    asdict(change) for change in batch.changes
                ],
                "basis": batch.basis,
                "covered_since": batch.covered_since,
                "covered_through": batch.covered_through,
            },
            "committed": {"format_issues": list(commit.format_issues)},
            "database_commit": asdict(commit.database_commit),
        }
        if isinstance(commit, AtomicLoadReceipt):
            staging["result"]["projection"] = {
                "model": commit.basis.model,
                "artifact": commit.basis.artifact,
            }
    return {
        "registration": _registration(registration),
        "staging": staging,
    }


def _start_reply(
    endpoints: LoaderEndpoints, folder: str, expected: StartExpectation
) -> dict[str, object]:
    try:
        return _foreground(endpoints.start_loaders(folder, expected))
    except OSError, RuntimeError:
        retained = endpoints.confirmed_registration(folder, expected)
        return {
            "registration": None
            if retained is None
            else _registration(retained),
            "staging": {
                "error": {
                    "code": "start_outcome_unknown",
                    "trace": None,
                    "additional_errors": [],
                },
                "warnings": [],
                "confirmed_effects": [],
            },
        }


def dispatch(
    endpoints: LoaderEndpoints, message: dict[str, object]
) -> dict[str, object]:
    """Dispatch only the declared EP38 start and EP39 stop calls."""
    method = None
    try:
        record = _record(message, "method", "folder", "context")
        method, folder = _text(record["method"]), _text(record["folder"])
        if method == "start_loaders":
            call = record["context"]
            fields = ("project", "attempt_id", "foreground_generation")
            projection = None
            raw = isinstance(call, dict) and "previous_generation" in call
            previous = None
            if raw:
                call = _record(call, *fields, "previous_generation")
                if call["previous_generation"] is not None:
                    previous = _text(call["previous_generation"])
            elif isinstance(call, dict) and "projection" in call:
                call = _record(call, *fields, "projection")
                identity = _record(call["projection"], "model", "artifact")
                projection = {
                    key: _text(value) for key, value in identity.items()
                }
            else:
                call = _record(call, *fields)
            args = (
                _binding(call["project"]),
                _text(call["attempt_id"]),
                _text(call["foreground_generation"]),
            )
            expected: StartExpectation
            if raw:
                expected = RawStartExpectation(*args, previous)
            elif projection is None:
                expected = StartExpectation(*args)
            else:
                expected = AtomicStartExpectation(*args, projection)
            return _start_reply(endpoints, folder, expected)
        if method == "stop_loaders":
            call = _record(
                record["context"], "project", "registered_by", "invocation_id"
            )
            request = RemovalEvidence(
                _binding(call["project"]),
                _text(call["registered_by"]),
                _text(call["invocation_id"]),
            )
            removed = endpoints.stop_loaders(folder, request)
            return {
                "removal": {
                    "project": asdict(
                        project_binding(removed.registration.project)
                    ),
                    "registered_by": removed.registration.attempt_id,
                    "invocation_id": removed.invocation_id,
                }
            }
        raise ValueError("Unknown loader method")
    except ValueError:
        return {
            "error": {
                "code": "invalid_input",
                "message": "Invalid loader call",
            }
        }
    except OSError, RuntimeError:
        code = (
            "stop_outcome_unknown"
            if method == "stop_loaders"
            else "start_outcome_unknown"
        )
        return {
            "error": {"code": code, "message": "Loader outcome not confirmed"}
        }
