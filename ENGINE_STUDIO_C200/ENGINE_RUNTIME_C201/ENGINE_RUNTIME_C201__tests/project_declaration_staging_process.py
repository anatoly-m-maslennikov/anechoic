"""Resident Loader integration: one exact Project Declaration, two generations."""

import argparse
from hashlib import sha256
from pathlib import Path

from .._loader_replies import _covers, start_loaders, stop_loaders
from .._staging_binding import verify_project_declaration
from ..test_support.native_loader.native_loader__shared import resident_loader
from .native_fixture import (
    native_project,
    next_committed_generation,
    prepare_source,
    reader,
)


def rejects_root(project, atoms, candidate):
    try:
        verify_project_declaration(project, atoms, candidate)
    except ValueError:
        return
    raise AssertionError(f"Invalid Project root accepted: {candidate.name}")


def check(binary, carrier):
    with native_project(binary) as (root, _, _, grants, adapter):
        project, atoms, source = prepare_source(root)
        exact = project / carrier.name
        rejects_root(project, atoms, exact)
        exact.mkdir()
        rejects_root(project, atoms, exact)
        exact.rmdir()
        exact.symlink_to(source)
        rejects_root(project, atoms, exact)
        exact.unlink()
        original = carrier.read_text(encoding="utf-8")
        exact.write_text(original, encoding="utf-8")
        unrelated = exact.with_name(
            "AN-S-9999-SWE-PROJECT_DECLARATION--unselected.md"
        )
        unrelated.write_text(original, encoding="utf-8")
        verify_project_declaration(project, atoms, exact)
        manifest = sha256(exact.read_bytes()).hexdigest()
        with resident_loader(
            adapter, grants, atoms, declaration=exact, manifest=manifest
        ) as (loader, binding):
            address = loader.address
            (writer_id,) = loader.writer_ids
            first = start_loaders(address, binding, "startup", "g1", writer_id)
            assert (
                first.registration is not None and first.stage is not None
            ), first
            committed, batch = first.stage["committed"], first.stage["batch"]
            assert (
                isinstance(committed, dict) and not committed["format_issues"]
            )
            assert isinstance(batch, dict)
            assert {
                change["path"] for change in batch["observed_effects"]
            } == {str(exact), str(source)}
            for path in (unrelated, exact / "descendant.md"):
                assert not _covers(binding, str(path))
            exact.write_text(
                original.replace(
                    "## Purpose\n", "## Purpose\n\nNative edit evidence.\n", 1
                ),
                encoding="utf-8",
            )
            rows = reader(adapter, grants)
            next_committed_generation(rows, ("g1",))
            actual = rows(
                "SELECT filename, valid_from, valid_until FROM "
                "anechoic_loader.stg_atoms ORDER BY filename, valid_from"
            )
            expected = sorted(
                (
                    [exact.name, 1, 2],
                    [exact.name, 2, None],
                    [source.name, 1, None],
                ),
                key=lambda row: (row[0], row[1]),
            )
            assert actual == expected, actual
            stopped = stop_loaders(address, binding, "startup", "stop-1")
            assert stopped.error is None and stopped.removal is not None, (
                stopped
            )
        assert loader.process.returncode == 0 and not address.exists()
    print(
        "PASS real resident Loader committed exact Declaration and edit, excluded sibling and descendant, then removed the registration"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("carrier", type=Path)
    args = parser.parse_args()
    check(args.binary.resolve(strict=True), args.carrier.resolve(strict=True))
