"""Disposable receipt controls using an existing generated Stage 1 plan."""

import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import stage1_effect_cases
from .live_canary_receipts import CanaryReceiptError, verify_receipts

_IMAGE = "sha256:" + "a" * 64
_CHECKOUT = Path(__file__).resolve().parents[3]
_TESTS = Path(__file__).resolve().parent.relative_to(_CHECKOUT)
_RUNNER = _TESTS / "run_orbstack_smoke.sh"
_LIBRARIES = Path("ENGINE_STUDIO_C200/LIBRARIES")


def _run(*args, cwd):
    return subprocess.run(
        args, cwd=cwd, check=True, capture_output=True, text=True
    )


def _git_repository(root, generated_plan, native_plan):
    """Freeze the real receipt checker and native case generator with their imports."""
    _run("git", "init", "-q", cwd=root)
    _run(
        "git",
        "config",
        "user.email",
        "canary-control@example.invalid",
        cwd=root,
    )
    _run("git", "config", "user.name", "Canary Control", cwd=root)
    (root / "frozen.txt").write_text("frozen\n", encoding="utf-8")
    _write(
        root
        / "LAYER_4_ENGINE_STUDIO_C14/FEATURE_PROGRAMMATIC/IWE_CONSOLE_C43"
        / "APP_IWE_CONSOLE/FEATURE_IWE_CONSOLE_FRONTEND/package-lock.json",
        "{}\n",
    )
    studio_path = Path("_anechoic_anechoic/ENGINE_STUDIO_C200")
    paths = {
        studio_path / pin["path"]
        for case in json.loads(generated_plan)["cases"]
        for pin in case["carrier_provenance"].values()
    }
    for case in json.loads(native_plan)["cases"]:
        paths.add(Path(case["command_path"]))
        paths.update(Path(row["path"]) for row in case["authorities"])
        for row in case["bindings"]:
            paths.update(
                (
                    Path(row["active_authority"]["path"]),
                    Path(row["binding_path"]),
                    Path(row["source_path"]),
                )
            )
    paths.update(
        {
            _RUNNER,
            _TESTS / "live_canary_receipts.py",
            _TESTS / "stage1_effect_cases.py",
            _TESTS / "startup_release_cases.py",
            _LIBRARIES / "__init__.py",
            _LIBRARIES / "schema_setup/__init__.py",
            _LIBRARIES / "schema_setup/declarations.py",
            _LIBRARIES / "schema_setup/schema_setup__shared.py",
            _LIBRARIES / "DB_ADAPTER_C209/db_adapter__shared.py",
            _LIBRARIES / "DB_ADAPTER_C209/_c209_receipt.py",
            _LIBRARIES / "DB_ADAPTER_C209/_c209_request.py",
            _LIBRARIES / "DB_ADAPTER_C209/open_read/open_read__shared.py",
            _LIBRARIES / "DB_ADAPTER_C209/open_write/open_write__shared.py",
            _LIBRARIES
            / "DB_ADAPTER_C209/provision_database/provision_database__shared.py",
            _LIBRARIES / "DB_ADAPTER_C209/read_sql/read_sql__shared.py",
            _LIBRARIES / "DB_ADAPTER_C209/write_sql/write_sql__shared.py",
            Path("AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"),
            Path(
                "_anechoic_anechoic/01_TIER_1_ARCHITECTURE/"
                "AN-S-3039-SWE-COMPONENT_DECLARATION--declare-engine-studio.md"
            ),
        }
    )
    for relative in sorted(paths):
        dest = root / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((_CHECKOUT / relative).read_bytes())
    _write(
        root / _TESTS / "orbstack_mcp_smoke.py",
        "import sys\nimport tomllib\nfrom pathlib import Path\n"
        "args = sys.argv\n"
        'assert args[2] == "http://127.0.0.1:9876"\n'
        'fixture = Path(args[args.index("--fixture") + 1])\n'
        'peer = Path(args[args.index("--peer-fixture") + 1])\n'
        'build = Path(args[args.index("--effect-cases") + 1]).parent\n'
        'out = Path(args[args.index("--effect-receipt") + 1])\n'
        'assert fixture == out.parent / "Project A + 東京" and peer == out.parent / "Peer Project 汉"\n'
        "assert all(path == path.resolve(strict=True) and path.is_dir() "
        "for path in (fixture, peer))\n"
        'settings = tomllib.loads((out.parent / "settings.toml").read_text(encoding="utf-8"))\n'
        'assert settings == {"enabled_projects": ["/project", "/peer"], "mcp_port": 7777, '
        '"mcp_project_folders": {"/project": str(fixture), "/peer": str(peer)}}\n'
        'assert list(settings["mcp_project_folders"]) == ["/peer", "/project"]\n'
        'out.write_bytes((build / "local-tools/verified-effect-cases.json").read_bytes())\n'
        'print("MCP effect control")\n',
    )
    _run("git", "add", ".", cwd=root)
    _run("git", "commit", "-qm", "frozen", cwd=root)
    return _run("git", "rev-parse", "HEAD", cwd=root).stdout.strip()


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _receipts(root, revision, generated_plan, native_plan):
    build, smoke = root / "build", root / "smoke"
    build.mkdir()
    _write(build / "source.revision", revision + "\n")
    _run(
        "git",
        "clone",
        "-q",
        str(root / "source"),
        str(build / "source"),
        cwd=root,
    )
    for name in (
        "static-resource-caps.exit",
        "static-node.exit",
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
    ):
        _write(build / name, "0\n")
    artifact = build / "stage1-native-startup-cases.json"
    artifact.write_bytes(native_plan)
    python = "/fixture/engine-python"
    binary = "/fixture/anechoic-db-kernel"
    atoms = build / "source" / "_anechoic_anechoic/ENGINE_STUDIO_C200"
    case = json.loads(native_plan)["cases"][0]
    name = case["case_id"]
    command_path = case["command_path"]
    command_digest = sha256(
        (build / "source" / command_path).read_bytes()
    ).hexdigest()
    _write(
        build / "functional-process.json",
        json.dumps(
            {
                "phase": "functional-process",
                "python_executable": python,
                "c202_binary": binary,
                "c202_binary_sha256": "1" * 64,
                "status": "passed",
                "exit_code": 0,
                "checked_manifest": [
                    {
                        "name": name,
                        "generated_case_sha256": sha256(
                            native_plan
                        ).hexdigest(),
                        "command_path": command_path,
                        "command_module": case["command_module"],
                        "command_sha256": command_digest,
                    }
                ],
                "commands": [
                    {
                        "name": name,
                        "status": "passed",
                        "exit_code": 0,
                        "command": [
                            python,
                            "-B",
                            "-m",
                            case["command_module"],
                            binary,
                            str(atoms),
                            str(artifact),
                        ],
                    }
                ],
            }
        ),
    )
    _write(build / "local-tools" / "launcher.exit", "0\n")
    (build / "stage1-effect-cases.json").write_bytes(generated_plan)
    cases = stage1_effect_cases.Stage1EffectCases.load(
        build / "stage1-effect-cases.json"
    )
    _write(
        build / "local-tools" / "verified-effect-cases.json",
        json.dumps(
            {
                "schema": "stage1-mcp-effect-cases/v1",
                "plan_sha256": cases.plan_sha256,
                "verified_case_ids": list(cases.cases),
            }
        )
        + "\n",
    )
    for path in (build / "build.iid", build / "image.id"):
        _write(path, _IMAGE + "\n")
    _write(build / "pre-smoke-test-suite.elapsed-ms", "800000\n")
    return build, smoke


def _smoke_control(root, build, smoke, source, revision):
    docker = root / "bin/docker"
    trace = root / "docker.calls"
    _write(
        docker,
        f'''#!/bin/sh
set -eu
printf '%s\\n' "$*" >> "{trace}"
[ "$1 $2" = "--context orbstack" ]
shift 2
case "$1" in
    image) case "$5" in *Config.Labels*) echo studio ;; *) echo {_IMAGE} ;; esac ;;
    inspect) case "$4" in
        '{{{{.Image}}}}') echo {_IMAGE} ;;
        '{{{{.State.Running}}}}') echo true ;;
        '{{{{.State.ExitCode}}}}') echo 0 ;;
        *) exit 99 ;;
    esac ;;
    port) echo '7777/tcp -> 127.0.0.1:9876' ;;
    logs) printf '%s\\n' ' C201 INFO start_project done ' ' C201 INFO start_project done ' \\
        ' C201 INFO start_shared_services done ' 'Application shutdown complete' \\
        'Application shutdown complete' ;;
    run)
        [ "$5 $6" = "-p 127.0.0.1:9876:7777" ]
        case " $* " in *' --port '*) exit 99 ;; esac
        echo simulated-container
        ;;
    rm) echo simulated-container ;;
    exec|stop) : ;;
    *) exit 99 ;;
esac
''',
    )
    docker.chmod(0o755)
    arguments = (
        _IMAGE,
        str(smoke),
        "9876",
        "--require-tools",
        "--effect-cases",
        str(build / "stage1-effect-cases.json"),
    )
    env = {
        **os.environ,
        "ENGINE_PYTHON": sys.executable,
        "PATH": os.pathsep.join(
            (str(docker.parent), os.environ.get("PATH", os.defpath))
        ),
    }

    def invoke(needle=None, runner=_RUNNER):
        result = subprocess.run(
            ("sh", str(runner), *arguments),
            cwd=source,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if needle is None:
            assert result.returncode == 0, result.stderr or result.stdout
        else:
            assert result.returncode != 0 and needle in result.stderr, (
                result.stderr
            )
            assert not smoke.exists() and not trace.exists()

    invoke(
        "run the smoke script from the invoking source checkout",
        _CHECKOUT / _RUNNER,
    )
    _write(build / "source.revision", "b" * 40 + "\n")
    invoke("invoking source checkout differs from frozen source.revision")
    _write(build / "source.revision", revision + "\n")
    _write(source / "frozen.txt", "modified without moving HEAD\n")
    invoke("invoking source checkout worktree differs")
    _write(source / "frozen.txt", "frozen\n")
    invoke()
    assert trace.is_file()


def _expect_failure(build, smoke, source, needle):
    try:
        verify_receipts(build, smoke, source)
    except CanaryReceiptError as error:
        if needle not in str(error):
            raise AssertionError(
                f"Expected {needle!r}, got {error!s}"
            ) from error
    else:
        raise AssertionError("Invalid receipt set was accepted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("effect_cases", type=Path)
    parser.add_argument("native_cases", type=Path)
    args = parser.parse_args()
    generated_plan = args.effect_cases.read_bytes()
    native_plan = args.native_cases.read_bytes()
    with TemporaryDirectory(prefix="studio-canary-receipts-") as temporary:
        root = Path(temporary).resolve(strict=True)
        source = root / "source"
        source.mkdir()
        revision = _git_repository(source, generated_plan, native_plan)
        build, smoke = _receipts(root, revision, generated_plan, native_plan)
        _smoke_control(root, build, smoke, source, revision)
        _write(smoke / "smoke.elapsed-ms", "50000\n")
        cases = stage1_effect_cases.Stage1EffectCases.load(
            build / "stage1-effect-cases.json"
        )
        observed = verify_receipts(build, smoke, source)
        if (observed.source_revision, observed.image_id) != (revision, _IMAGE):
            raise AssertionError(
                "Verified receipt identity differs from written evidence"
            )
        assert observed.suite_timing(50_000) == {
            "pre_smoke_elapsed_ms": 800_000,
            "smoke_elapsed_ms": 50_000,
            "canary_elapsed_ms": 50_000,
            "test_suite_elapsed_ms": 900_000,
            "target_ms": 900_000,
            "within_target": True,
        }
        assert observed.suite_timing(50_001)["within_target"] is False
        outside_case_inventory = source / "frozen.txt"
        _write(outside_case_inventory, "modified without moving HEAD\n")
        _expect_failure(
            build, smoke, source, "selected source checkout worktree differs"
        )
        _write(outside_case_inventory, "frozen\n")
        unexpected = build / "source" / "unexpected.runtime"
        _write(unexpected, "not in the build archive\n")
        _expect_failure(build, smoke, source, "frozen source worktree differs")
        unexpected.unlink()
        timer = smoke / "smoke.elapsed-ms"
        timer.unlink()
        _expect_failure(build, smoke, source, "smoke.elapsed-ms")
        _write(timer, "-1\n")
        _expect_failure(build, smoke, source, "not elapsed milliseconds")
        _write(timer, "50000\n")
        for name in (
            "static-node.exit",
            "static-carrier-capture.exit",
            "static-model.exit",
            "static-realization.exit",
            "static-formal-statements.exit",
            "native-case-generation.exit",
            "case-source-bindings.exit",
        ):
            gate = build / name
            gate.unlink()
            _expect_failure(build, smoke, source, name)
            _write(gate, "1\n")
            _expect_failure(build, smoke, source, name)
            _write(gate, "0\n")
        _write(build / "source.revision", "b" * 40 + "\n")
        _expect_failure(
            build, smoke, source, "selected source checkout differs"
        )
        _write(build / "source.revision", revision + "\n")
        _write(build / "build.iid", "sha256:" + "b" * 64 + "\n")
        _expect_failure(build, smoke, source, "build.iid and image.id")
        _write(build / "build.iid", _IMAGE + "\n")
        _write(smoke / "stage1-smoke.image", "sha256:" + "b" * 64 + "\n")
        _expect_failure(build, smoke, source, "stage1-smoke.image differs")
        _write(smoke / "stage1-smoke.image", _IMAGE + "\n")
        smoke_revision = smoke / "stage1-smoke.source.revision"
        smoke_revision.unlink()
        _expect_failure(
            build,
            smoke,
            source,
            "Missing readable stage1-smoke.source.revision",
        )
        _write(smoke_revision, "b" * 40 + "\n")
        _expect_failure(
            build, smoke, source, "stage1-smoke.source.revision differs"
        )
        _write(smoke_revision, revision + "\n")
        _write(
            smoke / "verified-effect-cases.json",
            json.dumps(
                {
                    "schema": "stage1-mcp-effect-cases/v1",
                    "plan_sha256": "0" * 64,
                    "verified_case_ids": list(cases.cases),
                }
            )
            + "\n",
        )
        _expect_failure(
            build, smoke, source, "smoke verified-effect-cases receipt"
        )
        _write(
            smoke / "verified-effect-cases.json",
            json.dumps(
                {
                    "schema": "stage1-mcp-effect-cases/v1",
                    "plan_sha256": cases.plan_sha256,
                    "verified_case_ids": list(cases.cases),
                }
            )
            + "\n",
        )
        (smoke / "verified-effect-cases.json").unlink()
        _expect_failure(
            build,
            smoke,
            source,
            "smoke verified-effect-cases receipt is not readable JSON",
        )
        _write(
            smoke / "verified-effect-cases.json",
            json.dumps(
                {
                    "schema": "stage1-mcp-effect-cases/v1",
                    "plan_sha256": cases.plan_sha256,
                    "verified_case_ids": list(cases.cases),
                }
            )
            + "\n",
        )
        generated_native = build / "stage1-native-startup-cases.json"
        wrong_schema = json.loads(native_plan)
        wrong_schema["schema"] = "unrecognized/v1"
        _write(generated_native, json.dumps(wrong_schema))
        _expect_failure(
            build,
            smoke,
            source,
            "Native generated case plan has the wrong schema",
        )
        generated_native.write_bytes(native_plan + b"\n")
        _expect_failure(
            build,
            smoke,
            source,
            "Native case plan differs from the frozen Active Spec export",
        )
        generated_native.write_bytes(native_plan)
        functional = build / "functional-process.json"
        original = functional.read_text()
        wrong_command = json.loads(original)
        wrong_command["checked_manifest"][0]["command_sha256"] = "0" * 64
        _write(functional, json.dumps(wrong_command))
        _expect_failure(
            build,
            smoke,
            source,
            "Native case receipt does not bind the frozen command",
        )
        wrong_argument = json.loads(original)
        wrong_argument["commands"][0]["command"][-1] = (
            "/fixture/other-cases.json"
        )
        _write(functional, json.dumps(wrong_argument))
        _expect_failure(
            build,
            smoke,
            source,
            "does not bind the executed command arguments",
        )
        _write(functional, "{}\n")
        _expect_failure(build, smoke, source, "passing registered cases")
        _write(functional, original)
        (smoke / "container.removed").unlink()
        _expect_failure(build, smoke, source, "container.removed")
        first = next(iter(cases.cases.values()))
        path = first["carrier_provenance"]["mcp"]["path"]
        frozen_carrier = (
            build / "source" / "_anechoic_anechoic/ENGINE_STUDIO_C200" / path
        )
        with frozen_carrier.open("ab") as changed:
            changed.write(b"\nChanged after the case plan was generated.\n")
        _expect_failure(
            build,
            smoke,
            source,
            "Release plan does not match frozen Active carriers",
        )
    print(
        "PASS disposable live-canary receipt controls reject incomplete or mismatched evidence"
    )


if __name__ == "__main__":
    main()
