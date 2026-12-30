"""Pre-build functional gate against the actual C201 launcher, without Docker."""

import argparse
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from .local_mcp_atom_effects import DISPOSABLE_OWNER, check_atom_effects
from .orbstack_mcp_smoke import (
    STUDIO_CARRIER,
    check_peer_absence,
    check_session,
    session_bindings,
    studio_settings,
)
from .stage1_effect_cases import Stage1EffectCases

ENTRYPOINT = "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.runtime_start__shared"
ROOT_CARRIER = Path("AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md")


def wait_for_session(path, child):
    deadline = monotonic() + 120
    while monotonic() < deadline and child.poll() is None:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        sleep(0.1)
    raise RuntimeError(
        "Local Studio did not publish a session; see launcher.log"
    )


def stop(child):
    if child.poll() is None:
        child.terminate()
    try:
        return child.wait(timeout=20)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=10)
        raise


def verify_session(path, child, port, folders):
    session = wait_for_session(path, child)
    session_bindings(session, set(folders), expected_port=port)
    if session["projects"] != [
        {"project_folder": folder} for folder in folders
    ]:
        raise RuntimeError("Local session changed enabled Project order")
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise RuntimeError("Local session must have mode 0600")


def require_session_path_absent(path):
    if os.path.lexists(path):
        raise RuntimeError(f"Unexpected local session residue: {path.name}")


def check(package, evidence, *, stage1_effect_cases=None):
    cases = (
        Stage1EffectCases.load(stage1_effect_cases)
        if stage1_effect_cases is not None
        else None
    )
    evidence.mkdir()
    with TemporaryDirectory(
        prefix="studio-local-tools-", dir="/tmp"
    ) as scratch:
        base = Path(scratch).resolve()
        project, peer, state = base / "project", base / "peer", base / "state"
        for root in (project, peer):
            (root / DISPOSABLE_OWNER).mkdir(parents=True)
            declaration = root / STUDIO_CARRIER
            declaration.parent.mkdir()
            shutil.copy2(ROOT_CARRIER, root)
            shutil.copy2(STUDIO_CARRIER, declaration)
        state.mkdir(mode=0o700)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as binder:
            binder.bind(("127.0.0.1", 0))
            listener_port = binder.getsockname()[1]
        settings = base / "settings.toml"
        settings.write_text(
            studio_settings(
                {str(project): str(project), str(peer): str(peer)},
                mcp_port=listener_port,
            ),
            encoding="utf-8",
        )
        session_path = state / "session.json"
        pending_path = session_path.with_suffix(".pending")
        with (evidence / "launcher.log").open("w", encoding="utf-8") as log:
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    ENTRYPOINT,
                    "--settings",
                    str(settings),
                    "--state",
                    str(state),
                    "--package",
                    str(package),
                ],
                env=os.environ.copy(),
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                verify_session(
                    session_path,
                    child,
                    listener_port,
                    (str(project), str(peer)),
                )
                url = f"http://127.0.0.1:{listener_port}"
                authored = check_session(
                    str(project),
                    url,
                    check_local_effects=partial(
                        check_atom_effects, project, stage1_cases=cases
                    ),
                    stage1_cases=cases,
                    runtime_root=str(project),
                )
                check_session(
                    str(peer),
                    url,
                    check_local_effects=partial(
                        check_peer_absence,
                        authored,
                        peer_root=peer,
                        wire_root=str(peer),
                    ),
                )
                require_session_path_absent(pending_path)
            finally:
                exit_code = stop(child)
                (evidence / "launcher.exit").write_text(
                    f"{exit_code}\n", encoding="utf-8"
                )
        if exit_code != 0:
            raise RuntimeError("Local launcher did not shut down cleanly")
        require_session_path_absent(session_path)
        require_session_path_absent(pending_path)
        print("PASS ordered private session record and clean session removal")
    if cases is not None:
        with (evidence / "verified-effect-cases.json").open(
            "x", encoding="utf-8"
        ) as report:
            json.dump(cases.receipt(), report, sort_keys=True)
            report.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "host_package",
        type=Path,
        help="Verified host-native Lean and C202 package, not the Linux bundle",
    )
    parser.add_argument("evidence", type=Path, help="Fresh evidence directory")
    parser.add_argument(
        "--effect-cases",
        type=Path,
        help=(
            "Checked ReleaseEffectTrace.lean stage1-mcp-effect-cases/v1 JSON; "
            "when omitted this remains a diagnostic-only standalone smoke"
        ),
    )
    args = parser.parse_args()
    check(
        args.host_package.resolve(strict=True),
        args.evidence.resolve(),
        stage1_effect_cases=(
            args.effect_cases.resolve(strict=True)
            if args.effect_cases is not None
            else None
        ),
    )


if __name__ == "__main__":
    main()
