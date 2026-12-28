"""Closed receipt checks for the private AN-S-4737@3 live-canary harness.

This module never launches a container, connects to a Project, or performs a
write.  It rejects incomplete evidence rather than inferring a passed gate.
"""

import json
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from typing import Never

from pydantic import BaseModel

from .stage1_effect_cases import Stage1EffectCases
from .startup_release_cases import generate as generate_native_cases

_GIT_REVISION = re.compile(r"[0-9a-f]{40,64}")
_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
_STATIC_NODE_LOCK = Path(
    "LAYER_4_ENGINE_STUDIO_C14/FEATURE_PROGRAMMATIC/IWE_CONSOLE_C43/"
    "APP_IWE_CONSOLE/FEATURE_IWE_CONSOLE_FRONTEND/package-lock.json"
)
_REQUIRED_BUILD_EXITS = (
    "static-resource-caps.exit",
    "static-carrier-capture.exit",
    "static-model.exit",
    "static-realization.exit",
    "static.exit",
    "static-formal-statements.exit",
    "release-spec.exit",
    "native-case-generation.exit",
    "case-source-bindings.exit",
    "local-tools.exit",
    "functional-process.exit",
    "build.exit",
)


class CanaryReceiptError(RuntimeError):
    """A required canary prerequisite is absent, malformed, or mismatched."""


class CanaryReceipts(BaseModel, strict=True, extra="forbid", frozen=True):
    source_revision: str
    image_id: str
    stage1_cases_sha256: str
    pre_smoke_elapsed_ms: int
    smoke_elapsed_ms: int

    def suite_timing(self, canary_elapsed_ms: int) -> dict[str, int | bool]:
        total = (
            self.pre_smoke_elapsed_ms
            + self.smoke_elapsed_ms
            + canary_elapsed_ms
        )
        return {
            "pre_smoke_elapsed_ms": self.pre_smoke_elapsed_ms,
            "smoke_elapsed_ms": self.smoke_elapsed_ms,
            "canary_elapsed_ms": canary_elapsed_ms,
            "test_suite_elapsed_ms": total,
            "target_ms": 900_000,
            "within_target": total <= 900_000,
        }


def _fail(message) -> Never:
    raise CanaryReceiptError(message)


def _canonical_directory(value, label):
    path = Path(value)
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise CanaryReceiptError(
            f"{label} is not an existing directory: {path}"
        ) from error
    if not resolved.is_dir():
        _fail(f"{label} is not a directory: {resolved}")
    return resolved


def _exact_text(path, label):
    try:
        value = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise CanaryReceiptError(
            f"Missing readable {label}: {path}"
        ) from error
    if not value.endswith("\n") or value.count("\n") != 1:
        _fail(f"{label} is not one exact newline-terminated value")
    return value[:-1]


def _elapsed_ms(path):
    value = _exact_text(path, path.name)
    if not re.fullmatch(r"0|[1-9][0-9]{0,14}", value):
        _fail(f"{path.name} is not elapsed milliseconds")
    return int(value)


def _zero_exit(path, label):
    if _exact_text(path, label) != "0":
        _fail(f"{label} did not record exit status 0")


def _json_object(path, label):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CanaryReceiptError(
            f"{label} is not readable JSON: {path}"
        ) from error
    if not isinstance(value, dict):
        _fail(f"{label} is not a JSON object")
    return value


def _nonempty_file(path, label):
    try:
        if not Path(path).is_file() or Path(path).stat().st_size == 0:
            _fail(f"Missing nonempty {label}: {path}")
    except OSError as error:
        raise CanaryReceiptError(
            f"Missing readable {label}: {path}"
        ) from error


def _git_revision(root, label):
    try:
        value = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise CanaryReceiptError(
            f"Could not resolve {label} Git revision"
        ) from error
    if not _GIT_REVISION.fullmatch(value):
        _fail(f"{label} Git revision is not a full object ID")
    return value


def _source_revision(build):
    revision = _exact_text(build / "source.revision", "source.revision")
    if not _GIT_REVISION.fullmatch(revision):
        _fail("source.revision is not a full frozen Git revision")
    return revision


def _require_checkout_revision(root, revision, label):
    if _git_revision(root, label) != revision:
        _fail(f"{label} differs from frozen source.revision")


def _require_clean_checkout(root, label):
    try:
        changes = subprocess.check_output(
            [
                "git",
                "-C",
                str(root),
                "status",
                "--porcelain",
                "--untracked-files=normal",
            ],
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise CanaryReceiptError(
            f"Could not verify the {label} worktree"
        ) from error
    if changes:
        _fail(f"The {label} worktree differs from its frozen revision")


def _stage1_cases(release_cases, frozen):
    try:
        cases = Stage1EffectCases.load(release_cases)
        cases.verify_current_carriers(
            frozen / "_anechoic_anechoic/ENGINE_STUDIO_C200"
        )
        return cases
    except (OSError, ValueError) as error:
        raise CanaryReceiptError(
            f"Release plan does not match frozen Active carriers: {error}"
        ) from error


def _stage1_receipt(cases, verified_cases, label):
    receipt = _json_object(verified_cases, label)
    expected = {
        "schema": "stage1-mcp-effect-cases/v1",
        "plan_sha256": cases.plan_sha256,
        "verified_case_ids": list(cases.cases),
    }
    if receipt != expected:
        _fail(f"{label} does not exactly match release Spec cases")
    return cases.plan_sha256


def _native_plan_identity(native_plan, frozen):
    try:
        raw = native_plan.read_bytes()
        plan = json.loads(raw)
    except (OSError, ValueError) as error:
        raise CanaryReceiptError(
            "Native generated case plan is unreadable"
        ) from error
    if (
        not isinstance(plan, dict)
        or set(plan) != {"schema", "cases"}
        or plan["schema"] != "native-startup-release-cases/v1"
        or not isinstance(plan["cases"], list)
    ):
        _fail("Native generated case plan has the wrong schema")
    case_ids = [
        case.get("case_id") if isinstance(case, dict) else None
        for case in plan["cases"]
    ]
    if not case_ids or not all(
        isinstance(case_id, str) and case_id for case_id in case_ids
    ):
        _fail("Native generated case inventory is invalid")
    try:
        expected = generate_native_cases(frozen)
    except (OSError, ValueError) as error:
        raise CanaryReceiptError(
            f"Could not derive native cases from frozen Active Spec: {error}"
        ) from error
    generated = (
        json.dumps(expected, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    if raw != generated:
        _fail("Native case plan differs from the frozen Active Spec export")
    return plan["cases"], sha256(raw).hexdigest()


def _functional_receipt(path, native_plan, frozen):
    cases, digest = _native_plan_identity(native_plan, frozen)
    receipt = _json_object(path, "functional-process receipt")
    commands, manifest = (
        receipt.get("commands"),
        receipt.get("checked_manifest"),
    )
    if (
        receipt.get("phase") != "functional-process"
        or receipt.get("status") != "passed"
        or receipt.get("exit_code") != 0
        or not isinstance(commands, list)
        or not isinstance(manifest, list)
        or not commands
        or len(commands) != len(manifest)
    ):
        _fail(
            "functional-process receipt does not record passing registered cases"
        )
    if len(manifest) != len(cases):
        _fail("Native case receipt does not match the generated inventory")
    python, binary = _native_executables(receipt)
    atoms = frozen / "_anechoic_anechoic/ENGINE_STUDIO_C200"
    for command, entry, case in zip(commands, manifest, cases, strict=True):
        _verify_functional_case(command, entry, case["case_id"], digest)
        actual = frozen / case["command_path"]
        try:
            command_digest = sha256(actual.read_bytes()).hexdigest()
        except OSError as error:
            raise CanaryReceiptError(
                "Frozen native command is not readable"
            ) from error
        if (
            entry.get("command_path") != case["command_path"]
            or entry.get("command_module") != case["command_module"]
            or entry.get("command_sha256") != command_digest
        ):
            _fail("Native case receipt does not bind the frozen command")
        if command.get("command") != [
            python,
            "-B",
            "-m",
            case["command_module"],
            binary,
            str(atoms),
            str(native_plan),
        ]:
            _fail(
                "Native case receipt does not bind the executed command arguments"
            )


def _native_executables(receipt):
    python, binary, binary_digest = (
        receipt.get("python_executable"),
        receipt.get("c202_binary"),
        receipt.get("c202_binary_sha256"),
    )
    if (
        not all(
            isinstance(path, str) and Path(path).is_absolute()
            for path in (python, binary)
        )
        or not isinstance(binary_digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", binary_digest)
    ):
        _fail(
            "Native case receipt does not identify the Python and C202 executables"
        )
    return python, binary


def _verify_functional_case(command, entry, case_id, digest):
    if not isinstance(command, dict) or not isinstance(entry, dict):
        _fail("functional-process receipt contains a malformed case")
    if (
        entry.get("name") != case_id
        or entry.get("generated_case_sha256") != digest
        or command.get("name") != case_id
        or command.get("status") != "passed"
        or command.get("exit_code") != 0
    ):
        _fail("functional-process receipt has an unverified case")


def verify_receipts(build_evidence, smoke_evidence, source_root):
    """Return the exact frozen source/image identity or raise explicitly.

    ``source_root`` is the checkout selected for the candidate invocation; it
    must still resolve to the frozen revision.  All paths are explicit inputs
    so a later live driver cannot silently substitute a recent artifact.
    """
    build = _canonical_directory(build_evidence, "build evidence")
    smoke = _canonical_directory(smoke_evidence, "smoke evidence")
    source = _canonical_directory(source_root, "selected source checkout")

    revision = _source_revision(build)
    _require_checkout_revision(source, revision, "selected source checkout")
    frozen = build / "source"
    if (
        _git_revision(
            _canonical_directory(frozen, "frozen source"), "frozen source"
        )
        != revision
    ):
        _fail("frozen source directory differs from source.revision")

    for name in _REQUIRED_BUILD_EXITS:
        _zero_exit(build / name, name)
    if (frozen / _STATIC_NODE_LOCK).is_file():
        _zero_exit(build / "static-node.exit", "static-node.exit")
    _zero_exit(build / "local-tools" / "launcher.exit", "host launcher.exit")
    _functional_receipt(
        build / "functional-process.json",
        build / "stage1-native-startup-cases.json",
        frozen,
    )
    cases = _stage1_cases(build / "stage1-effect-cases.json", frozen)
    plan_sha256 = _stage1_receipt(
        cases,
        build / "local-tools" / "verified-effect-cases.json",
        "local verified-effect-cases receipt",
    )
    _stage1_receipt(
        cases,
        smoke / "verified-effect-cases.json",
        "smoke verified-effect-cases receipt",
    )

    image_id = _exact_text(build / "image.id", "build image.id")
    iid = _exact_text(build / "build.iid", "build.iid")
    if not _IMAGE_ID.fullmatch(image_id) or iid != image_id:
        _fail(
            "build.iid and image.id are not the same full immutable image ID"
        )
    if (
        _exact_text(smoke / "stage1-smoke.image", "stage1-smoke.image")
        != image_id
    ):
        _fail("stage1-smoke.image differs from the built immutable image ID")
    smoke_revision = "stage1-smoke.source.revision"
    if _exact_text(smoke / smoke_revision, smoke_revision) != revision:
        _fail(f"{smoke_revision} differs from frozen source.revision")
    if _exact_text(smoke / "image.id", "smoke image.id") != image_id:
        _fail("smoke image.id differs from the built immutable image ID")
    _zero_exit(smoke / "container.exit", "smoke container.exit")
    _nonempty_file(smoke / "container.log", "smoke container.log")
    _nonempty_file(smoke / "container.removed", "smoke container.removed")
    _nonempty_file(smoke / "smoke.log", "smoke.log")
    _require_clean_checkout(source, "selected source checkout")
    _require_clean_checkout(frozen, "frozen source")
    return CanaryReceipts(
        source_revision=revision,
        image_id=image_id,
        stage1_cases_sha256=plan_sha256,
        pre_smoke_elapsed_ms=_elapsed_ms(
            build / "pre-smoke-test-suite.elapsed-ms"
        ),
        smoke_elapsed_ms=_elapsed_ms(smoke / "smoke.elapsed-ms"),
    )
