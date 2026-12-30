"""Run the authorized Stage 1 live Project canary against one exact candidate.

This private operator driver is deliberately not a release or cutover command.
It starts only the immutable IID already bound to passing build and smoke
receipts, on an explicit non-production loopback port.  It never retries a
write, replays a run, stops production, or deletes through a public tool.
"""

import argparse
import json
import re
import shutil
import subprocess
from functools import partial
from ipaddress import IPv4Address
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from time import monotonic, monotonic_ns, sleep
from uuid import uuid4

from ..project_discovery import declaration_selection
from .live_canary_cleanup import CanaryFiles, Evidence
from .live_canary_receipts import verify_receipts
from .local_mcp_atom_effects import check_atom_effects
from .orbstack_mcp_smoke import (
    PACKAGED_MCP_PORT,
    check_session,
    session_bindings,
    studio_settings,
)
from .stage1_effect_cases import Stage1EffectCases

_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
_CONTAINER_ID = re.compile(r"[a-z0-9][a-z0-9_.-]{0,127}")
_COMPONENT_DIRECTORY = re.compile(r"[^/]+_(C[0-9]+)")


class CanaryDriverError(RuntimeError):
    """The live canary was not authorized to write, or did not settle."""


def _canonical_directory(value, label):
    path = Path(value)
    try:
        path = path.resolve(strict=True)
    except OSError as error:
        raise CanaryDriverError(
            f"{label} is not an existing directory: {path}"
        ) from error
    if not path.is_dir() or not path.is_absolute():
        raise CanaryDriverError(
            f"{label} is not a canonical directory: {path}"
        )
    return path


def _contained(child, parent, label):
    try:
        child.relative_to(parent)
    except ValueError as error:
        raise CanaryDriverError(
            f"{label} is outside its declared parent"
        ) from error
    return child


def _port(value, label):
    try:
        port = int(value)
    except (TypeError, ValueError) as error:
        raise CanaryDriverError(
            f"{label} is not an integer TCP port"
        ) from error
    if not 1 <= port <= 65535:
        raise CanaryDriverError(f"{label} must be between 1 and 65535")
    return port


def _exact_iid(value):
    if not _IMAGE_ID.fullmatch(value):
        raise CanaryDriverError(
            "Verified candidate is not a full immutable IID"
        )
    return value


def _docker(*arguments, capture=False):
    command = ("docker", "--context", "orbstack", *arguments)
    if capture:
        return subprocess.check_output(command, text=True).strip()
    subprocess.run(command, check=True)


def _inspect_candidate(image_id):
    observed = _docker(
        "image",
        "inspect",
        image_id,
        "--format",
        '{{.Id}} {{.Os}}/{{.Architecture}} {{index .Config.Labels "org.anechoic.runtime.stack"}}',
        capture=True,
    )
    if observed != f"{image_id} linux/arm64 studio":
        raise CanaryDriverError(
            "Candidate image identity, platform, or Studio label differs from verified IID"
        )


def _database_mountpoint(project):
    path = project / ".anechoic_runtime"
    if path.is_symlink() or not path.is_dir():
        raise CanaryDriverError(
            f"Expected an existing Project database mountpoint: {path}"
        )
    return path


def _launch_command(
    container, image_id, project, settings, state, database_home, port
):
    """Let C207 accept Docker forwarding while exposing only host loopback."""
    return (
        "run",
        "-d",
        "--name",
        container,
        "-p",
        f"127.0.0.1:{port}:{PACKAGED_MCP_PORT}",
        "--mount",
        f"type=bind,source={project},target=/project",
        "--mount",
        f"type=bind,source={database_home},target=/project/.anechoic_runtime",
        "--mount",
        f"type=bind,source={settings},target=/etc/anechoic/settings.toml,readonly",
        "--mount",
        f"type=bind,source={state},target=/var/lib/anechoic",
        image_id,
        "--settings",
        "/etc/anechoic/settings.toml",
        "--listen",
        str(IPv4Address(0)),
    )


def _session(state, child, timeout=120):
    path = state / "session.json"
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise CanaryDriverError(
                    "Candidate wrote malformed transport session"
                ) from error
            if not isinstance(payload, dict):
                raise CanaryDriverError(
                    "Candidate transport session is not an object"
                )
            return payload
        if (
            _docker(
                "inspect",
                "--format",
                "{{.State.Running}}",
                child,
                capture=True,
            )
            != "true"
        ):
            raise CanaryDriverError(
                "Candidate exited before publishing its transport session"
            )
        sleep(0.1)
    raise CanaryDriverError("Candidate did not publish its transport session")


def _selected_binding(session, project):
    try:
        folder = str(project)
        return session_bindings(
            session, {folder}, expected_port=PACKAGED_MCP_PORT
        )[folder]
    except RuntimeError as error:
        raise CanaryDriverError(str(error)) from error


def _verify_publication(child, host_port):
    if _docker("port", child, capture=True) != (
        f"{PACKAGED_MCP_PORT}/tcp -> 127.0.0.1:{host_port}"
    ):
        raise CanaryDriverError(
            "Candidate did not publish its exact loopback MCP port"
        )


def _teardown_candidate(container, *, required):
    """Stop and remove only this canary; never hide acceptance teardown loss."""
    errors = []
    try:
        running = _docker(
            "inspect",
            "--format",
            "{{.State.Running}}",
            container,
            capture=True,
        )
        if running != "true":
            raise CanaryDriverError(
                "Canary container stopped before required teardown"
            )
        _docker("stop", "--time", "20", container)
    except (CanaryDriverError, OSError, subprocess.SubprocessError) as error:
        errors.append(error)
    try:
        _docker("rm", container)
    except (OSError, subprocess.SubprocessError) as error:
        errors.append(error)
    if errors and required:
        raise CanaryDriverError(
            "Canary container teardown did not settle"
        ) from errors[0]


def _verify_write_scope(project, control, component, component_id):
    """Reject an operator path mismatch before C218 can write anywhere.

    Follow native Component directories, not nested Projects or archives.
    The lifecycle tool still owns declaration and transition admission.
    """
    try:
        selected = declaration_selection(project)
    except (OSError, ValueError) as error:
        raise CanaryDriverError(
            "Cannot select the exact live Project Declaration"
        ) from error
    if selected.control != control:
        raise CanaryDriverError(
            "Explicit control directory does not match the live Project Declaration"
        )
    pending = [control]
    candidates = []
    while pending:
        for path in pending.pop().iterdir():
            if match := _COMPONENT_DIRECTORY.fullmatch(path.name):
                if match[1] == component_id:
                    candidates.append(path)
                if path.is_dir() and not path.is_symlink():
                    pending.append(path)
    if candidates != [component]:
        raise CanaryDriverError(
            "Explicit Component directory is not the unique matching live Project directory"
        )


def _validate_scope(project, control, component):
    project = _canonical_directory(project, "live Project")
    control = _contained(
        _canonical_directory(control, "declared Project control directory"),
        project,
        "declared Project control directory",
    )
    component = _contained(
        _canonical_directory(component, "admitted Component directory"),
        control,
        "admitted Component directory",
    )
    if component == control:
        raise CanaryDriverError(
            "Admitted Component directory must not be the control directory"
        )
    return project, control, component


def run(
    build_evidence,
    smoke_evidence,
    source_root,
    project,
    control,
    component_id,
    component_directory,
    candidate_port,
    production_port,
):
    """Run one canary attempt without touching uncertain writes on error.

    Success requires the selected Project query, saved file effects, and exact
    cleanup. Earlier failures get best-effort teardown; strict teardown never repeats.
    """
    started_ns = monotonic_ns()
    receipts = verify_receipts(build_evidence, smoke_evidence, source_root)
    image_id = _exact_iid(receipts.image_id)
    project, control, component_directory = _validate_scope(
        project, control, component_directory
    )
    _database_mountpoint(project)
    if not re.fullmatch(r"C[0-9]+", component_id):
        raise CanaryDriverError(
            "Admitted Component must be an explicit Component ID"
        )
    candidate_port = _port(candidate_port, "candidate port")
    production_port = _port(production_port, "production port")
    if candidate_port == production_port:
        raise CanaryDriverError(
            "Candidate port must differ from the explicit production port"
        )
    _verify_write_scope(project, control, component_directory, component_id)
    cases = Stage1EffectCases.load(
        Path(build_evidence) / "stage1-effect-cases.json"
    )
    if cases.plan_sha256 != receipts.stage1_cases_sha256:
        raise CanaryDriverError(
            "Generated effect plan changed after receipt verification"
        )

    container = f"studio-live-canary-{uuid4().hex}"
    if not _CONTAINER_ID.fullmatch(container):
        raise AssertionError("Generated invalid Docker container identifier")
    _inspect_candidate(image_id)
    with TemporaryDirectory(prefix="studio-live-canary-") as scratch:
        scratch = Path(scratch).resolve(strict=True)
        settings, state = scratch / "settings.toml", scratch / "state"
        state.mkdir(mode=0o700)
        settings.write_text(
            studio_settings(
                {"/project": str(project)}, mcp_port=PACKAGED_MCP_PORT
            ),
            encoding="utf-8",
        )
        _database_mountpoint(project)
        database_home = Path(mkdtemp(prefix="studio-live-canary-db-")).resolve(
            strict=True
        )
        teardown_attempted = False
        try:
            child = _docker(
                *_launch_command(
                    container,
                    image_id,
                    project,
                    settings,
                    state,
                    database_home,
                    candidate_port,
                ),
                capture=True,
            )
            if not child:
                raise CanaryDriverError(
                    "Docker did not return a canary container ID"
                )
            _selected_binding(_session(state, child), project)
            _verify_publication(child, candidate_port)
            with Evidence(
                Path(source_root).resolve(strict=True), uuid4().hex
            ) as evidence:
                files = CanaryFiles(
                    project, control, component_directory, evidence
                )
                check_session(
                    str(project),
                    f"http://127.0.0.1:{candidate_port}",
                    require_tools=True,
                    check_local_effects=partial(
                        check_atom_effects,
                        project,
                        component=component_id,
                        live_files=files,
                        stage1_cases=cases,
                    ),
                    stage1_cases=cases,
                    runtime_root="/project",
                )
                cases.complete()
                teardown_attempted = True
                _teardown_candidate(container, required=True)
                shutil.rmtree(database_home)
                if database_home.exists():
                    raise CanaryDriverError(
                        "Disposable canary database cleanup was not verified"
                    )
                evidence.record(
                    "canary_complete",
                    source_revision=receipts.source_revision,
                    image_id=image_id,
                    stage1_cases_sha256=cases.plan_sha256,
                    project_root=str(project),
                    component_id=component_id,
                    container_id=child,
                    candidate_port=candidate_port,
                    **receipts.suite_timing(
                        (monotonic_ns() - started_ns) // 1_000_000
                    ),
                )
        except Exception as error:
            if database_home.exists():
                raise CanaryDriverError(
                    f"{error}; disposable canary database retained at {database_home}"
                ) from error
            raise
        finally:
            if not teardown_attempted:
                _teardown_candidate(container, required=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_evidence", type=Path)
    parser.add_argument("smoke_evidence", type=Path)
    parser.add_argument("source_root", type=Path)
    parser.add_argument(
        "project", type=Path, help="Explicit canonical live Project root"
    )
    parser.add_argument(
        "control",
        type=Path,
        help="Explicit declared Project control directory",
    )
    parser.add_argument("component_id", help="Explicit admitted Component ID")
    parser.add_argument(
        "component_directory",
        type=Path,
        help="Explicit existing admitted Component directory",
    )
    parser.add_argument(
        "candidate_port", help="Explicit non-production loopback host port"
    )
    parser.add_argument(
        "production_port", help="Explicit production host port; never used"
    )
    args = parser.parse_args()
    try:
        run(**vars(args))
    except (
        CanaryDriverError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"LIVE CANARY BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
