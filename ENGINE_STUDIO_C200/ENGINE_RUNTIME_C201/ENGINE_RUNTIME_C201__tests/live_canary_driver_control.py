"""No-live disposable controls for the private live-canary driver."""

import subprocess
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from httpx import Response
from pydantic import BaseModel

from . import live_canary_driver as driver

_IMAGE = "sha256:" + "a" * 64


class _Evidence(BaseModel):
    record: Callable[..., None]


class _Files(BaseModel):
    expected_path: Callable[[str, int, str], Path]
    evidence: _Evidence


class _Cases(BaseModel):
    plan_sha256: str

    def complete(self):
        return None


class _Receipts(BaseModel):
    image_id: str
    stage1_cases_sha256: str
    source_revision: str

    def suite_timing(self, _elapsed_ms):
        return {}


def _expect(error, action, text):
    try:
        action()
    except error as caught:
        if text not in str(caught):
            raise AssertionError(
                f"Expected {text!r}, got {caught!s}"
            ) from caught
    else:
        raise AssertionError(f"Expected {error.__name__}")


def _scope(root):
    project = root / "project"
    control = project / "_anechoic_project"
    component = control / "C14"
    for directory in (
        component / "01_draft",
        component / "02_ready",
        project / ".anechoic_runtime",
    ):
        directory.mkdir(parents=True)
    (component / "component.md").write_text("published\n", encoding="utf-8")
    return project.resolve(), control.resolve(), component.resolve()


def check_explicit_scope_and_ports():
    with TemporaryDirectory(prefix="studio-live-canary-driver-") as temporary:
        root = Path(temporary)
        project, control, component = _scope(root)
        assert driver._validate_scope(project, control, component) == (
            project,
            control,
            component,
        )
        _expect(
            driver.CanaryDriverError,
            lambda: driver._validate_scope(project, control, control),
            "must not be the control",
        )
        _expect(
            driver.CanaryDriverError,
            lambda: driver._port(0, "candidate port"),
            "between 1 and 65535",
        )
        _expect(
            driver.CanaryDriverError,
            lambda: driver._exact_iid("anechoic-studio:latest"),
            "full immutable IID",
        )


def check_candidate_command_is_scoped():
    with TemporaryDirectory(prefix="studio-live-canary-driver-") as temporary:
        root = Path(temporary)
        project, _, _ = _scope(root)
        settings, state, database_home = (
            root / "settings.toml",
            root / "state",
            root / "db",
        )
        state.mkdir()
        database_home.mkdir()
        command = driver._launch_command(
            "studio-live-canary-control",
            _IMAGE,
            project,
            settings,
            state,
            database_home,
            18870,
        )
        assert command[:5] == (
            "run",
            "-d",
            "--name",
            "studio-live-canary-control",
            "-p",
        )
        assert "127.0.0.1:18870:8000" in command
        assert f"type=bind,source={project},target=/project" in command
        assert (
            f"type=bind,source={database_home},target=/project/.anechoic_runtime"
            in command
        )
        assert (
            driver._database_mountpoint(project)
            == project / ".anechoic_runtime"
        )
        (project / ".anechoic_runtime").rmdir()
        _expect(
            driver.CanaryDriverError,
            lambda: driver._database_mountpoint(project),
            "Expected an existing Project database mountpoint",
        )
        assert (
            f"type=bind,source={settings},target=/etc/anechoic/settings.toml,readonly"
            in command
        )
        assert f"type=bind,source={state},target=/var/lib/anechoic" in command
        assert _IMAGE in command
        assert command[-2:] == ("--listen", str(driver.IPv4Address(0)))


def check_session_requires_complete_selected_project():
    complete = {
        "projects": [
            {
                "root": "/project",
                "instance": "instance",
                "token": "secret-not-printed",
                "model_basis": "a" * 64,
                "atomic_foreground": {
                    "model_basis": "a" * 64,
                    "artifact": "b" * 64,
                    "selection": {
                        "attempt_id": "start-instance",
                        "generation": "generation-instance",
                    },
                    "database_commit": {
                        "connection_id": "writer",
                        "transaction_id": "start-instance/stage",
                        "commit_id": "commit",
                    },
                },
            }
        ]
    }
    assert driver._selected_binding(complete)["root"] == "/project"
    _expect(
        driver.CanaryDriverError,
        lambda: driver._selected_binding({"projects": []}),
        "exactly the selected Project",
    )
    incomplete = {"projects": [{**complete["projects"][0], "token": ""}]}
    _expect(
        driver.CanaryDriverError,
        lambda: driver._selected_binding(incomplete),
        "lacks complete",
    )


def _component_request(component_id, source):
    payload = {
        "result": {
            "isError": False,
            "structuredContent": {
                "has_more": False,
                "column_count": 2,
                "rows": [[component_id, source]],
            },
        }
    }

    def request(method, *, number, params):
        assert method == "tools/call" and number == 6
        assert params["name"] == "query_run"
        assert params["arguments"]["sql"].endswith(
            f"WHERE c.id = '{component_id}'"
        )
        return Response(200, json=payload)

    return request


def _files(project, component):
    def expected_path(atom_id, version, status):
        directory = "02_ready" if status == "ready" else "01_draft"
        ref = atom_id if status == "ready" else f"{atom_id}@{version}-draft"
        return component / directory / f"{ref}-SPEC-DECISION--canary.md"

    return _Files(
        expected_path=expected_path,
        evidence=_Evidence(record=lambda *_args, **_kwargs: None),
    )


def check_published_component_mismatch_blocks_effects():
    with TemporaryDirectory(prefix="studio-live-canary-driver-") as temporary:
        root = Path(temporary)
        project, _, component = _scope(root)
        binding = {"model_basis": "basis"}
        files = _files(project, component)
        _expect(
            driver.CanaryDriverError,
            lambda: driver._verify_admitted_component(
                _component_request(
                    "C14", "/project/_anechoic_project/other/component.md"
                ),
                binding,
                project,
                component,
                "C14",
                files,
            ),
            "differs from published C214 placement",
        )


def check_required_teardown_failure_blocks_acceptance():
    calls = []

    def failed_stop(*arguments, capture=False):
        calls.append(arguments)
        if arguments[0] == "inspect":
            return "true"
        if arguments[0] == "stop":
            raise subprocess.CalledProcessError(1, arguments)
        return ""

    with patch.object(driver, "_docker", side_effect=failed_stop):
        _expect(
            driver.CanaryDriverError,
            lambda: driver._teardown_candidate("canary", required=True),
            "teardown did not settle",
        )
    assert any(call[0] == "rm" for call in calls)


def check_database_cleanup_follows_confirmed_teardown():
    _check_database_cleanup(fail_teardown=False)
    _check_database_cleanup(fail_teardown=True)


def _check_database_cleanup(*, fail_teardown):
    with TemporaryDirectory(prefix="studio-live-canary-driver-") as temporary:
        root = Path(temporary)
        project, control, component = _scope(root)
        cases = _Cases(plan_sha256="plan")
        receipts = _Receipts(
            image_id=_IMAGE,
            stage1_cases_sha256="plan",
            source_revision="revision",
        )
        log = MagicMock()
        database_home = root / "disposable-db"
        database_home.mkdir()
        (database_home / "project.duckdb").write_bytes(b"candidate")

        def teardown_effect(*args, **kwargs):
            assert database_home.is_dir()
            if fail_teardown:
                raise driver.CanaryDriverError("teardown did not settle")

        def verify_cleanup(*args, **kwargs):
            assert teardown.call_count == 1 and not database_home.exists()

        teardown = MagicMock(side_effect=teardown_effect)
        record = log.__enter__.return_value.record
        record.side_effect = verify_cleanup
        with (
            patch.object(driver, "verify_receipts", return_value=receipts),
            patch.object(driver.Stage1EffectCases, "load", return_value=cases),
            patch.object(driver, "_inspect_candidate"),
            patch.object(driver, "mkdtemp", return_value=str(database_home)),
            patch.object(driver, "_docker", return_value="candidate-id"),
            patch.object(driver, "_session"),
            patch.object(
                driver,
                "_selected_binding",
                return_value={
                    "instance": "project-instance",
                    "model_basis": "model-basis",
                    "token": "fixture-token-not-evidence",
                },
            ),
            patch.object(driver, "Evidence", return_value=log),
            patch.object(driver, "CanaryFiles"),
            patch.object(driver, "check_session"),
            patch.object(driver, "_teardown_candidate", teardown),
        ):
            arguments = (
                root,
                root,
                root,
                project,
                control,
                "C14",
                component,
                18870,
                8000,
            )
            if fail_teardown:
                _expect(
                    driver.CanaryDriverError,
                    lambda: driver.run(*arguments),
                    str(database_home),
                )
            else:
                driver.run(*arguments)
        assert teardown.call_count == 1 and teardown.call_args.kwargs == {
            "required": True
        }
        if fail_teardown:
            assert (
                database_home / "project.duckdb"
            ).read_bytes() == b"candidate"
            record.assert_not_called()
        else:
            record.assert_called_once_with(
                "canary_complete",
                source_revision="revision",
                image_id=_IMAGE,
                stage1_cases_sha256="plan",
                project_root=str(project),
                project_instance="project-instance",
                model_basis="model-basis",
                component_id="C14",
                container_id="candidate-id",
                candidate_port=18870,
            )


def check_absent_receipts_never_reach_docker():
    with TemporaryDirectory(prefix="studio-live-canary-driver-") as temporary:
        root = Path(temporary)
        project, control, component = _scope(root)
        build, smoke = root / "build", root / "smoke"
        build.mkdir()
        smoke.mkdir()
        with patch.object(driver, "_inspect_candidate") as inspect:
            _expect(
                Exception,
                lambda: driver.run(
                    build,
                    smoke,
                    root,
                    project,
                    control,
                    "C14",
                    component,
                    18870,
                    8000,
                ),
                "source.revision",
            )
            inspect.assert_not_called()


def main():
    for check in (
        check_explicit_scope_and_ports,
        check_candidate_command_is_scoped,
        check_session_requires_complete_selected_project,
        check_published_component_mismatch_blocks_effects,
        check_required_teardown_failure_blocks_acceptance,
        check_database_cleanup_follows_confirmed_teardown,
        check_absent_receipts_never_reach_docker,
    ):
        check()
        print(f"PASS {check.__name__}", flush=True)
    print(
        "PASS disposable live-canary driver controls; no Docker or live MCP used"
    )


if __name__ == "__main__":
    main()
