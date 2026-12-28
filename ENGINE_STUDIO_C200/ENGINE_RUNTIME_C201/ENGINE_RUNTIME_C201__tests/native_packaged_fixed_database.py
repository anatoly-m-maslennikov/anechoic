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
from .._atomic_resident import AtomicPublication, atomic_resident_projects
from ..project_discovery import discover_enabled_projects
from ..runtime_start__shared import installed
from .local_mcp_tool_gate import ROOT_CARRIER, STUDIO_CARRIER


def check_intervening_file(startup, selected, state, target):
    state.mkdir(mode=0o700)
    (owner,), running = startup.prepare_projects(
        selected, state, resident_staging=True
    )
    with running:
        marker = b"intervening file, never a retained startup candidate"
        target.write_bytes(marker)
        try:
            with (
                TestCase().assertRaises(DatabaseCallError) as refused,
                atomic_resident_projects((owner,), state / "loader.sock"),
            ):
                raise AssertionError("Unexpected loader startup")
            assert refused.exception.code == "database_exists"
            assert owner.readiness is None
            assert target.read_bytes() == marker
        finally:
            owner.stop()
    target.unlink()


def start_fixed(owner, state):
    with atomic_resident_projects((owner,), state / "loader.sock") as (
        resident,
    ):
        step = resident.start()
        assert step.stage is not None, step.error
        ready = resident.readiness
        assert isinstance(ready, AtomicPublication)
        return ready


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
            f"enabled_projects = {json.dumps([str(project)])}\n",
            encoding="utf-8",
        )
        selected = discover_enabled_projects(settings)
        assert len(selected) == 1
        assert (
            selected[0].manifest_sha256
            == sha256(ROOT_CARRIER.read_bytes()).hexdigest()
        )
        target = project / ".anechoic_runtime/project.duckdb"
        check_intervening_file(startup, selected, root / "race", target)
        first = root / "first"
        first.mkdir(mode=0o700)
        (fresh,), running = startup.prepare_projects(
            selected, first, resident_staging=True
        )
        assert fresh.admission.database_path == target and not target.exists()
        with running:
            original = start_fixed(fresh, first)
        assert target.is_file()
        stat = target.stat()
        assert not list(first.glob("**/*.duckdb"))
        entries = set(target.parent.iterdir())

        second = root / "second"
        second.mkdir(mode=0o700)
        (retained,), reopened = startup.prepare_projects(
            selected, second, resident_staging=True
        )
        assert retained.admission.database_path == target
        config = json.loads((second / "c202-grants.json").read_bytes())
        assert config["create_database"] == []
        with reopened:
            current = start_fixed(retained, second)
        assert (current.model_basis, current.artifact) == (
            original.model_basis,
            original.artifact,
        )
        assert current.selection != original.selection
        assert (
            current.database_commit.commit_id
            != original.database_commit.commit_id
        )
        reopened_stat = target.stat()
        assert (reopened_stat.st_dev, reopened_stat.st_ino) == (
            stat.st_dev,
            stat.st_ino,
        )
        assert set(target.parent.iterdir()) == entries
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
        "PASS resident packaged fixed-path fresh and retained Ready; "
        "intervening file refused; retained database reopened at the same inode"
    )


if __name__ == "__main__":
    main()
