"""Lower a checked watcher checkpoint delta in the owning STG transaction."""

import json
from pathlib import PurePosixPath

from ._checkpoint import Basis, Delta, FileEntry, FileVersion, inventory

READ_ROWS = (
    "SELECT path,parent_path,entry_kind,sha256,file_version,carrier_outcome,"
    "checkpoint_basis,changed_generation FROM anechoic_loader.stg_watch_checkpoint ORDER BY path"
)


ROWS_JSON = (
    "(SELECT coalesce(to_json(list(list_value(path,parent_path,entry_kind,sha256,file_version,carrier_outcome,"
    "checkpoint_basis,changed_generation::VARCHAR) ORDER BY path)), '[]'::JSON)::VARCHAR "
    "FROM anechoic_loader.stg_watch_checkpoint)"
)


def restore(basis: Basis, generation: int, rows):
    """Restore only a complete, internally consistent checkpoint for this generation."""
    files = {}
    folders = set()
    hashes = {}
    try:
        bound = basis.digest()
        for (
            path,
            parent,
            kind,
            digest,
            token,
            outcome,
            row_basis,
            changed,
        ) in rows:
            if (
                path in hashes
                or row_basis != bound
                or type(changed) is not int
                or not 0 < changed <= generation
            ):
                return None
            if path == ".":
                if (
                    parent is not None
                    or kind != "folder"
                    or changed != generation
                ):
                    return None
            elif parent != str(PurePosixPath(path).parent):
                return None
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
            ):
                return None
            hashes[path] = digest
            if kind == "folder" and token is None and outcome is None:
                folders.add(path)
            elif (
                kind == "file"
                and outcome in ("staged", "rejected")
                and isinstance(token, str)
            ):
                parts = json.loads(token)
                if not isinstance(parts, list) or len(parts) != 3:
                    return None
                identity, change_token, trusted = parts
                if (
                    not isinstance(identity, str)
                    or not isinstance(change_token, str)
                    or type(trusted) is not bool
                ):
                    return None
                files[path] = FileEntry(
                    digest,
                    FileVersion(identity, change_token, trusted),
                    outcome,
                )
            else:
                return None
        if "." not in folders:
            return None
        snapshot = inventory(
            basis, generation, files=files, folders=folders, root_readable=True
        )
    except (TypeError, ValueError):
        return None
    return (
        snapshot
        if hashes
        == {path: entry.digest for path, entry in snapshot.entries.items()}
        else None
    )


_ROOT_GUARD = (
    "(?::VARCHAR IS NULL AND NOT EXISTS (SELECT 1 FROM anechoic_loader.stg_watch_checkpoint)) "
    "OR EXISTS (SELECT 1 FROM anechoic_loader.stg_watch_checkpoint "
    "WHERE path='.' AND checkpoint_basis=? AND changed_generation=?)"
)


def _encode(delta: Delta) -> str:
    rows = []
    basis = delta.basis.digest()
    for path, entry in delta.upsert:
        file = isinstance(entry, FileEntry)
        rows.append(
            {
                "path": path,
                "parent_path": None
                if path == "."
                else str(PurePosixPath(path).parent),
                "entry_kind": "file" if file else "folder",
                "sha256": entry.digest,
                "file_version": entry.version.encode()
                if isinstance(entry, FileEntry)
                else None,
                "carrier_outcome": entry.outcome
                if isinstance(entry, FileEntry)
                else None,
                "checkpoint_basis": basis,
                "changed_generation": delta.generation,
            }
        )
    return json.dumps(
        rows, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


def statements(request, delta: Delta, *, atomic: bool):
    """Called inside the pinned STG commit; a stale delta aborts the whole batch."""
    if delta.basis.project != request.scope.project:
        raise ValueError("Checkpoint is not bound to the staged Project")
    if atomic:
        generation = "(SELECT number FROM temp.main.c211_attempt_generation)"
        generation_args = []
    else:
        generation = "(SELECT generation_no FROM anechoic_loader.stg_ops_load_attempts WHERE attempt_id=?)"
        generation_args = [request.attempt_id]
    guard, guard_args = (
        (
            _ROOT_GUARD,
            [
                delta.previous_root_basis,
                delta.previous_root_basis,
                delta.predecessor,
            ],
        )
        if delta.previous_rows is None
        else (ROWS_JSON + " = ?", [delta.previous_rows])
    )
    return [
        (
            "SELECT CASE WHEN "  # noqa: S608 - fixed generation expression and root guard
            + generation
            + " = ? AND (SELECT generation_no FROM anechoic_loader.stg_ops_load_attempts "
            "WHERE generation=? AND status='done' AND retained) IS NOT DISTINCT FROM ?::UBIGINT "
            "AND ("
            + guard
            + ") THEN true ELSE error('Invalid checkpoint predecessor or generation') END;",
            [
                *generation_args,
                delta.generation,
                request.previous_generation,
                delta.predecessor,
                *guard_args,
            ],
        ),
        (
            "DELETE FROM anechoic_loader.stg_watch_checkpoint;"
            if delta.previous_rows is not None
            else "DELETE FROM anechoic_loader.stg_watch_checkpoint WHERE path IN "
            "(SELECT json_extract_string(value, '$') FROM json_each(?::JSON));",
            []
            if delta.previous_rows is not None
            else [json.dumps(delta.removed)],
        ),
        (
            "INSERT INTO anechoic_loader.stg_watch_checkpoint "
            "(path,parent_path,entry_kind,sha256,file_version,carrier_outcome,checkpoint_basis,changed_generation) "
            "SELECT row.path,row.parent_path,row.entry_kind,row.sha256,row.file_version,row.carrier_outcome,"
            "row.checkpoint_basis,row.changed_generation FROM (SELECT unnest(json_transform_strict(?::JSON, "
            '\'[{"path":"VARCHAR","parent_path":"VARCHAR","entry_kind":"VARCHAR","sha256":"VARCHAR",'
            '"file_version":"VARCHAR","carrier_outcome":"VARCHAR","checkpoint_basis":"VARCHAR",'
            '"changed_generation":"UBIGINT"}]\')) AS row) ON CONFLICT(path) DO UPDATE SET '
            "parent_path=excluded.parent_path,entry_kind=excluded.entry_kind,sha256=excluded.sha256,"
            "file_version=excluded.file_version,carrier_outcome=excluded.carrier_outcome,"
            "checkpoint_basis=excluded.checkpoint_basis,changed_generation=excluded.changed_generation;",
            [_encode(delta)],
        ),
    ]
