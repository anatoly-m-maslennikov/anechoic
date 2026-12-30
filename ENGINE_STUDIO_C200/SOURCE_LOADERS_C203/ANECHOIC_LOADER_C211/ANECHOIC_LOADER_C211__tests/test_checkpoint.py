"""Protect stable hash reuse and atomic checkpoint writes at the C211 boundary."""

import hashlib
import re
from dataclasses import replace
from pathlib import Path

import pytest

from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._checkpoint import (
    Basis,
    FileEntry,
    FileVersion,
    diff,
    folder_digest,
    inventory,
    reconcile_inventory,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._checkpoint_sql import (
    READ_ROWS,
    restore,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._staging import (
    stage_transaction,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    CapturedChange,
    Change,
    LoadRequest,
    Scope,
    StagedAtom,
)

BASIS = Basis("project", "/p", "fs:root", "AN-", 1)
TRUSTED = FileVersion("inode-1", "rev-1", True)
UNKNOWN = FileVersion("inode-2", "rev-1", False)


def test_recursive_hashes_and_only_trusted_versions_skip_capture():
    files = {
        "tree/AN-one.md": FileEntry.capture(b"one\r\n", TRUSTED, "staged"),
        "AN-two.md": FileEntry.capture(b"two", UNKNOWN, "rejected"),
    }
    prior = inventory(
        BASIS, 1, files=files, folders={"empty"}, root_readable=True
    )
    assert (
        files["tree/AN-one.md"].digest
        == hashlib.sha256(b"one\r\n").hexdigest()
    )
    assert prior.entries["tree"].digest == folder_digest(
        [("AN-one.md", "file", files["tree/AN-one.md"].digest)]
    )
    assert prior.entries["."].digest == folder_digest(
        [
            ("tree", "folder", prior.entries["tree"].digest),
            ("empty", "folder", folder_digest([])),
            ("AN-two.md", "file", files["AN-two.md"].digest),
        ]
    )
    calls = []

    def read(path, version):
        calls.append(path)
        return FileEntry.capture(b"changed", version, "staged")

    versions = {"tree/AN-one.md": TRUSTED, "AN-two.md": UNKNOWN}
    current = reconcile_inventory(
        BASIS, prior, 1, 2, versions, {"empty"}, read
    )
    assert calls == ["AN-two.md"]
    assert current.entries["."].digest != prior.entries["."].digest
    assert current.entries["tree"] == prior.entries["tree"]
    calls.clear()
    reconcile_inventory(
        replace(BASIS, root_identity="replacement"),
        prior,
        1,
        2,
        versions,
        set(),
        read,
    )
    assert calls == ["AN-two.md", "tree/AN-one.md"]
    assert prior.reuse(BASIS, 2, "tree/AN-one.md", TRUSTED) is None


def test_inventory_does_not_reuse_a_missing_root_or_accept_ambiguous_paths():
    lost = inventory(BASIS, 2, files={}, folders=set(), root_readable=False)
    assert not lost.entries
    assert lost.reuse(BASIS, 2, "x", TRUSTED) is None
    entry = FileEntry.capture(b"x", TRUSTED, "staged")
    for path in ("../x", "/x", "tree//x", "tree/./x"):
        with pytest.raises(ValueError, match="control-relative"):
            inventory(
                BASIS,
                2,
                files={path: entry},
                folders=set(),
                root_readable=True,
            )
    with pytest.raises(ValueError, match="ancestor or folder"):
        inventory(
            BASIS,
            2,
            files={"a": entry, "a/b": entry},
            folders=set(),
            root_readable=True,
        )


def _request(attempt, generation, previous):
    change = Change("changed" if previous else "created", "/p/AN-one.md")
    request = LoadRequest(
        attempt,
        Scope("project", "runtime", "instance"),
        "watcher",
        generation,
        previous,
        "continuous" if previous else "foreground",
        ("/p",),
        (change,),
    )
    captured = CapturedChange(
        change,
        StagedAtom("AN-one.md", change.path, {}, {"Summary": generation}),
    )
    return request, (captured,)


def test_raw_snapshot_reuses_only_the_retained_versions(tmp_path, monkeypatch):
    from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
        ReadContext,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._file_capture import (
        CheckpointInput,
        FileCapture,
    )
    from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
        RetainedCarrier,
        WatcherAdmission,
    )

    duckdb = pytest.importorskip("duckdb")
    root = tmp_path / "control"
    root.mkdir()
    (root / "empty").mkdir()
    keep, edit = [root / name for name in ("AN-keep.md", "AN-edit.md")]
    for path in [keep, edit, root / "ignored.md"]:
        path.write_bytes(b"---\r\nkey: value\r\n---\r\ninitial body\r\n")
    scope = Scope("project", "runtime", "instance")
    watcher = WatcherAdmission(scope, "watcher", (str(root),))
    basis = replace(BASIS, control_root=str(root))
    cold = FileCapture(
        watcher,
        raw_markdown=True,
        checkpoint=CheckpointInput(basis, None, 1, None, True),
    )
    first = LoadRequest(
        "attempt-1",
        scope,
        "watcher",
        "g1",
        None,
        "foreground",
        watcher.roots,
        tuple(Change("created", path) for path in cold.initial_paths()),
    )
    assert {change.path for change in first.changes} == {str(keep), str(edit)}
    captured = cold(first)
    assert captured.checkpoint is not None
    project = Path(__file__).resolve().parents[4]
    specs = (
        project
        / "_anechoic_anechoic/ENGINE_STUDIO_C200/SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211/02_ready"
    )
    db = duckdb.connect(":memory:")
    db.execute("CREATE SCHEMA anechoic_loader")
    for id in ("5853", "5935"):
        ddl = next(specs.glob(f"AN-S-{id}-*.md")).read_text()
        block = re.search(r"```sql\n(.*?)\n```", ddl, re.S)
        assert block is not None
        db.execute(block[1])
    db.execute(
        "CREATE TABLE anechoic_loader.stg_ops_load_attempts (attempt_id VARCHAR, status VARCHAR, generation VARCHAR, generation_no UBIGINT, retained BOOLEAN)"
    )

    def stage(request, capture):
        db.execute(
            "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES (?, 'started', NULL, NULL, false)",
            [request.attempt_id],
        )
        db.execute("BEGIN")
        for sql, arguments in stage_transaction(
            request,
            capture.changes,
            checkpoint=capture.checkpoint,
            raw_markdown=True,
        ):
            db.execute(sql, arguments)
        db.execute("COMMIT")

    stage(first, captured)
    prior = restore(
        captured.checkpoint.basis, 1, db.execute(READ_ROWS).fetchall()
    )
    assert prior is not None and "empty" in prior.entries
    edit.write_bytes(
        b"---\r\nkey: value\r\n---\r\nnew edited markdown body\r\n"
    )
    reads = []
    original_read = ReadContext.read

    def observe_reads(self, path, **kwargs):
        reads.append(path)
        return original_read(self, path, **kwargs)

    monkeypatch.setattr(ReadContext, "read", observe_reads)
    warm = FileCapture(
        watcher,
        raw_markdown=True,
        checkpoint=CheckpointInput(basis, 1, 2, prior, True),
    )
    request = LoadRequest(
        "attempt-2",
        scope,
        "watcher",
        "g2",
        "g1",
        "continuous",
        watcher.roots,
        tuple(Change("changed", path) for path in warm.initial_paths()),
        reconcile=True,
    )
    with monkeypatch.context() as no_evidence:
        no_evidence.setattr(
            "ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._file_capture.local_version_evidence",
            lambda *_: None,
        )
        fallback = FileCapture(
            watcher,
            raw_markdown=True,
            checkpoint=CheckpointInput(basis, 1, 2, prior, None),
        )
        assert all(
            not isinstance(change.carrier, RetainedCarrier)
            for change in fallback(request).changes
        )
        assert set(reads) == {keep, edit}
    reads.clear()
    reconciled = warm(request)
    assert reads == [edit]
    assert any(
        isinstance(change.carrier, RetainedCarrier)
        for change in reconciled.changes
    )
    stage(request, reconciled)
    assert db.execute(
        "SELECT filename, valid_from FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL ORDER BY filename"
    ).fetchall() == [("AN-edit.md", 2), ("AN-keep.md", 1)]
    assert db.execute(
        "SELECT changed_generation FROM anechoic_loader.stg_watch_checkpoint WHERE path='.'"
    ).fetchone() == (2,)

    assert reconciled.checkpoint is not None
    prior = restore(
        reconciled.checkpoint.basis, 2, db.execute(READ_ROWS).fetchall()
    )
    next_request = replace(
        request,
        attempt_id="attempt-3",
        previous_generation="g2",
        generation="g3",
    )
    next_capture = FileCapture(
        watcher,
        raw_markdown=True,
        checkpoint=CheckpointInput(basis, 2, 3, prior, True),
    )(next_request)
    db.execute(
        "DELETE FROM anechoic_loader.stg_atoms WHERE filename='AN-keep.md'"
    )
    with pytest.raises(
        duckdb.Error, match="Retained checkpoint carrier disagrees with STG"
    ):
        stage(next_request, next_capture)
    db.execute("ROLLBACK")
    assert db.execute(
        "SELECT changed_generation FROM anechoic_loader.stg_watch_checkpoint WHERE path='.'"
    ).fetchone() == (2,)


def test_stg_and_checkpoint_write_share_one_transaction():
    duckdb = pytest.importorskip("duckdb")
    project = Path(__file__).resolve().parents[4]
    ddl = next(
        (
            project
            / "_anechoic_anechoic/ENGINE_STUDIO_C200/SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211/02_ready"
        ).glob("AN-S-5935-*.md")
    )
    sql = re.search(r"```sql\n(.*?)\n```", ddl.read_text(), re.S)
    assert sql is not None
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE SCHEMA anechoic_loader")
    conn.execute(sql[1])
    conn.execute(
        "CREATE TABLE anechoic_loader.stg_ops_load_attempts (attempt_id VARCHAR, status VARCHAR, generation VARCHAR, generation_no UBIGINT, retained BOOLEAN)"
    )
    conn.execute(
        "CREATE TABLE anechoic_loader.stg_atoms (filepath VARCHAR, valid_from UBIGINT, valid_until UBIGINT, filename VARCHAR, header JSON, content JSON)"
    )

    def start(request, captures, delta):
        conn.execute(
            "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES (?, 'started', NULL, NULL, false)",
            [request.attempt_id],
        )
        conn.execute("BEGIN")
        for statement, args in stage_transaction(
            request, captures, checkpoint=delta
        ):
            conn.execute(statement, args)

    first, capture = _request("attempt-1", "generation-1", None)
    prior = inventory(
        BASIS,
        1,
        files={"AN-one.md": FileEntry.capture(b"one", TRUSTED, "staged")},
        folders={"empty"},
        root_readable=True,
    )
    start(first, capture, diff(None, prior))
    conn.execute("COMMIT")
    rows = conn.execute(READ_ROWS).fetchall()
    assert restore(BASIS, 1, rows) == prior
    assert restore(BASIS, 2, rows) is None
    assert restore(BASIS, 1, rows[:-1]) is None
    assert conn.execute(
        "SELECT path, sha256 FROM anechoic_loader.stg_watch_checkpoint ORDER BY path"
    ).fetchall() == sorted(
        (path, entry.digest) for path, entry in prior.entries.items()
    )
    second, capture = _request("attempt-2", "generation-2", "generation-1")
    current = inventory(
        BASIS,
        2,
        files={"AN-one.md": FileEntry.capture(b"two", TRUSTED, "staged")},
        folders=set(),
        root_readable=True,
    )
    delta = diff(prior, current)
    with pytest.raises(
        duckdb.Error, match="Invalid checkpoint predecessor or generation"
    ):
        start(second, capture, replace(delta, previous_root_basis="wrong"))
    conn.execute("ROLLBACK")
    assert conn.execute(
        "SELECT valid_from FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL"
    ).fetchall() == [(1,)]
    assert conn.execute(
        "SELECT changed_generation FROM anechoic_loader.stg_watch_checkpoint WHERE path='.'"
    ).fetchone() == (1,)
