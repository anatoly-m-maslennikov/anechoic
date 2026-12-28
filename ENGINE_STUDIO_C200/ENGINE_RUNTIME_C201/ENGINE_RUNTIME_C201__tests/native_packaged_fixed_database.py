"""Exercise fresh fixed-path startup and retained preflight in a disposable host package."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import DatabaseCallError
from .. import _atomic_resident, _loader_replies
from .._atomic_resident import atomic_resident_projects
from .._startup_marker import read_foreground
from ..packaged_admission import open_schema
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
    pending, release_reply = Event(), Event()
    start_loaders = _loader_replies._start_loaders

    def first_read(*args):
        observed = read_foreground(*args)
        if not pending.is_set():
            assert not observed
            pending.set()
        return observed

    def hold_reply(*args, **kwargs):
        assert pending.wait(5)
        reply = start_loaders(*args, **kwargs)
        if reply.error is None:
            assert release_reply.wait(15)
        return reply

    with (
        atomic_resident_projects((owner,), state / "loader.sock") as (
            resident,
        ),
        patch.object(
            _atomic_resident, "read_foreground", side_effect=first_read
        ),
        patch.object(
            _loader_replies, "_start_loaders", side_effect=hold_reply
        ) as start,
    ):
        try:
            observed = resident.start()
            assert start.call_count == 1
            assert pending.is_set() and resident.readiness is None
            assert (
                resident._exchange is not None
                and resident._exchange.reply is None
            )
            wrong = replace(observed.selection, startup_id="other-startup")
            with TestCase().assertRaisesRegex(
                ValueError, "unmatched startup foreground marker"
            ):
                adapter, handle, context = resident._startup_reader
                read_foreground(
                    adapter, handle, context, "wrong-selection", wrong
                )
        finally:
            release_reply.set()
        assert resident._exchange.done.wait(5)
        resident.check_startup()
        return observed


def check(startup):
    """Seed only the C214 catalog for reopen; assert foreground, not tool settlement."""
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
            assert fresh._tool_grants is not None
            open_schema(
                fresh._adapter,
                fresh._tool_grants[0],
                startup.structure,
                "fixture-C214",
            )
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
        assert (
            current.selection.model_sha256,
            current.selection.artifact_sha256,
        ) == (
            original.selection.model_sha256,
            original.selection.artifact_sha256,
        )
        assert current.selection.startup_id != original.selection.startup_id
        assert current.transaction_id != original.transaction_id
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
        "PASS fresh and retained exact foreground markers before EP38 reply, without Ready; "
        "wrong marker and intervening file refused; same retained inode; exact EP39 cleanup"
    )


if __name__ == "__main__":
    main()
