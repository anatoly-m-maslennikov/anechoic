"""Joined C201/C203/C211 native staging checks; run from a disposable Git archive."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.test_support.native_commit_relay__pub import (
    drop_relay,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.test_support.native_source_watcher__pub import (
    ObservedWatcher,
    await_batch,
)

from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._staging import (
    START_ATTEMPT,
)
from .._loader_replies import start_loaders, stop_loaders
from ..test_support.native_loader.native_loader__shared import resident_loader
from ..test_support.project_staging_runtime__shared import (
    ProjectStagingRuntime,
)
from ..test_support.staging_binding.staging_binding__shared import (
    ProjectStagingBinding,
)
from .native_fixture import (
    native_project,
    next_committed_generation,
    prepare_source,
    reader,
)


def make_owner(binding, observers):
    def watch(root, control):
        result = ObservedWatcher(root, control)
        observers.append(result)
        return result

    return ProjectStagingRuntime(binding, _watcher_factory=watch)


def assert_frozen(owner):
    try:
        owner.poll("never-dispatched", "never-accepted")
    except RuntimeError:
        pass
    else:
        raise AssertionError("A frozen owner dispatched another batch")


def verify_staged_history(rows, source, moved, evidence):
    records = rows(
        "SELECT filename, header, content, valid_from, valid_until FROM anechoic_loader.stg_atoms ORDER BY valid_from"
    )
    assert [(path, start, end) for path, _, _, start, end in records] == [
        (source.name, 1, 2),
        (source.name, 2, 3),
        (moved.name, 3, None),
    ], records
    for _, header, _, _, _ in records:
        assert json.loads(header)["atom_id"] == "AN-S-5352"
    initial, edited, renamed = (
        json.loads(content) for _, _, content, _, _ in records
    )
    assert "Runtime Fixture" not in initial
    assert edited == renamed == {**initial, "Runtime Fixture": evidence}


def reject_foreign_grant(binding, observers):
    wrong = replace(binding.batch_grant, instance_id="foreign-instance")
    try:
        make_owner(replace(binding, batch_grant=wrong), observers)
    except ValueError:
        assert observers == []
    else:
        raise AssertionError("Foreign grant admitted before watcher startup")


def check_start_edit_stop(binary):
    with native_project(binary) as (root, _, _, grants, adapter):
        _, atoms, source = prepare_source(root)
        authored = source.read_text()
        with resident_loader(
            adapter, grants, atoms, manifest="fixture-manifest"
        ) as (
            child,
            binding,
        ):
            address = child.address
            (writer_id,) = child.writer_ids
            first = start_loaders(
                address, binding, "foreground", "g1", writer_id
            )
            assert (
                first.registration is not None and first.stage is not None
            ), first
            evidence = "    authored code\n\ntrailing spaces  "
            source.write_text(
                authored.rstrip("\n")
                + f"\n\n## Runtime Fixture\n\n{evidence}\n"
            )
            rows = reader(adapter, grants)
            edited = next_committed_generation(rows, ("g1",))
            moved = atoms / "moved.md"
            source.rename(moved)
            next_committed_generation(rows, ("g1", edited))
            verify_staged_history(rows, source, moved, evidence)
            stopped = stop_loaders(address, binding, "foreground", "stop-1")
            assert stopped.error is None and stopped.removal is not None, (
                stopped
            )
        assert child.process.returncode == 0 and not address.exists()


def check_refused_attempt(binary):
    with native_project(binary) as (root, scope, _, grants, adapter):
        project, atoms, source = prepare_source(root)
        db = adapter(grants.writer)
        writer = db.open_write("refusal-owner")
        binding = ProjectStagingBinding(
            project, atoms, scope, db, writer, grants.statement, grants.batch
        )
        observers = []
        reject_foreign_grant(binding, observers)
        owner = make_owner(binding, observers)
        try:
            assert owner.start("baseline", "r1").result
            db.write_sql(
                writer,
                "seed-attempt",
                "seed-attempt",
                START_ATTEMPT,
                ["occupied"],
                context=grants.statement,
            )
            source.rename(atoms / "rename.md")
            reply = await_batch(owner, "occupied", "r2")
            assert (
                reply.error is not None
                and not reply.is_unknown
                and reply.confirmed_effects == ()
            )
            status = owner.status
            assert (
                status.frozen
                and not status.uncertain
                and status.generation == "r1"
            )
            assert status.pending is not None, status
            assert (
                status.pending.attempt_id == "occupied" and status.raw_events
            )
            assert_frozen(owner)
            assert reader(adapter, grants)(
                "SELECT attempt_id, status, generation FROM "
                "anechoic_loader.stg_ops_load_attempts ORDER BY attempt_id"
            ) == [
                ["baseline", "done", "r1"],
                ["occupied", "started", None],
            ]
        finally:
            owner.stop()


def check_unknown_commit(binary):
    with native_project(binary) as (root, scope, sock, grants, adapter):
        project, atoms, source = prepare_source(root)
        relay_path = root / "relay.sock"
        with drop_relay(relay_path, sock, "uncertain/stage") as relay:
            db = adapter(grants.writer, relay_path)
            binding = ProjectStagingBinding(
                project,
                atoms,
                scope,
                db,
                db.open_write("uncertainty-owner"),
                grants.statement,
                grants.batch,
            )
            owner = make_owner(binding, [])
            try:
                assert owner.start("baseline", "u1").result
                source.rename(atoms / "rename.md")
                reply = await_batch(owner, "uncertain", "u2")
                assert reply.is_unknown and len(reply.confirmed_effects) == 1
                status = owner.status
                assert status.uncertain and status.generation == "u1"
                assert status.pending is not None, status
                assert status.pending.generation == "u2" and status.raw_events
                assert_frozen(owner)
                assert (
                    relay.settled
                    and relay.forwards == 1
                    and not relay.failures
                )
                assert reader(adapter, grants)(
                    "SELECT status, generation FROM anechoic_loader.stg_ops_load_attempts "
                    "WHERE attempt_id = 'uncertain'"
                ) == [["done", "u2"]]
            finally:
                stopped = owner.stop()
            assert stopped.pending is not None, stopped
            assert (
                not stopped.active
                and stopped.uncertain
                and stopped.pending.generation == "u2"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[3]
    if (repo / ".git").exists():
        parser.error(
            "Run the native process check from an isolated Git archive"
        )
    binary = args.binary.resolve(strict=True)
    for check in (
        check_start_edit_stop,
        check_refused_attempt,
        check_unknown_commit,
    ):
        check(binary)
        print(f"PASS {check.__name__}", flush=True)


if __name__ == "__main__":
    main()
