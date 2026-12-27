"""Exercise fresh fixed-path startup and retained preflight in a disposable host package."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from unittest import TestCase

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import DatabaseCallError
from ..foreground_projection import foreground_start_failure
from ..packaged_admission import RetainedStartupUnavailable
from ..project_discovery import discover_enabled_projects
from ..runtime_start__shared import installed, start_project_foreground
from .local_mcp_tool_gate import ROOT_CARRIER, STUDIO_CARRIER


def check_intervening_file(startup, selected, state, target):
    state.mkdir(mode=0o700)
    (owner,), running = startup.prepare_projects(selected, state)
    with running:
        marker = b"intervening file, never a retained startup candidate"
        target.write_bytes(marker)
        try:
            with TestCase().assertRaises(DatabaseCallError) as refused:
                start_project_foreground(owner)
            assert refused.exception.code == "database_exists"
            assert owner.readiness is None
            assert target.read_bytes() == marker
        finally:
            owner.stop()
    target.unlink()


def check(startup):
    with TemporaryDirectory(prefix="fixed-db-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        project = root / "project"
        control = project / "_anechoic_anechoic"
        control.mkdir(parents=True)
        copy2(ROOT_CARRIER, project)
        copy2(STUDIO_CARRIER, control)
        settings = root / "settings.toml"
        settings.write_text(
            f"enabled_projects = {json.dumps([str(project)])}\n", encoding="utf-8"
        )
        selected = discover_enabled_projects(settings)
        assert len(selected) == 1
        assert selected[0].manifest_sha256 == sha256(ROOT_CARRIER.read_bytes()).hexdigest()
        target = project / ".anechoic_runtime/project.duckdb"
        check_intervening_file(startup, selected, root / "race", target)
        first = root / "first"
        first.mkdir(mode=0o700)
        (fresh,), running = startup.prepare_projects(selected, first)
        assert fresh.admission.database_path == target and not target.exists()
        with running:
            try:
                step = start_project_foreground(fresh)
                assert (
                    failure := foreground_start_failure(
                        step, ready=fresh.readiness is not None
                    )
                ) is None, failure
            finally:
                fresh.stop()
        assert target.is_file()
        assert not list(first.glob("**/*.duckdb"))
        entries = set(target.parent.iterdir())
        retained_bytes = {path: path.read_bytes() for path in entries if path.is_file()}

        second = root / "second"
        second.mkdir(mode=0o700)
        (retained,), reopened = startup.prepare_projects(selected, second)
        assert retained.admission.database_path == target
        config = json.loads((second / "c202-grants.json").read_bytes())
        assert config["create_database"] == []
        with reopened:
            try:
                with TestCase().assertRaisesRegex(
                    RetainedStartupUnavailable, "resident C211"
                ):
                    start_project_foreground(retained)
                assert retained.readiness is None
            finally:
                retained.stop()
        current = set(target.parent.iterdir())
        assert current == entries, (entries, current)
        assert all(path.read_bytes() == data for path, data in retained_bytes.items())
        assert not list(second.glob("**/*.duckdb"))


def main():
    def path(value):
        return Path(value).resolve(strict=True)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=path)
    parser.add_argument("--binary", type=path)
    args = parser.parse_args()
    startup = installed(args.package)
    if args.binary is not None:
        startup = replace(startup, binary=args.binary)
    check(startup)
    print(
        "PASS packaged fixed-path fresh Ready; intervening file refused; "
        "retained RO preflight gated, unchanged DB"
    )


if __name__ == "__main__":
    main()
