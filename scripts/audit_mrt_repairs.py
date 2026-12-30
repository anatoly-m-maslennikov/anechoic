"""Compare an exact MCP failure export with the Git checkout; never write carriers."""
import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath

import yaml

ARCHIVE_DIRS = frozenset({"09_archived", "099_archived", "999_archive", "999_archived", "99_archived"})


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        if len({self.construct_object(key) for key, _ in node.value}) != len(node.value):
            raise ValueError("duplicate header key")
        return super().construct_mapping(node, deep=deep)


def relative_path(row):
    path = PurePosixPath(row["path"])
    if path.parts[:2] != ("/", "project") or ".." in path.parts or path.name != row["filename"]:
        raise ValueError(f"unexpected staged path: {path}")
    relative = Path(*path.parts[2:])
    if relative.suffix != ".md" or ARCHIVE_DIRS.intersection(relative.parts[:-1]):
        raise ValueError(f"not a current Markdown carrier: {path}")
    return relative


def carrier(raw):
    first, rest = raw.splitlines(keepends=True)[0], raw.splitlines(keepends=True)[1:]
    if first.rstrip(b"\r\n") != b"---":
        raise ValueError("missing opening delimiter")
    end = next((i for i, line in enumerate(rest) if line.rstrip(b"\r\n") == b"---"), None)
    if end is None:
        raise ValueError("missing closing delimiter")
    loader = UniqueLoader(b"".join(rest[:end]))
    try:
        header = loader.get_single_data()
    finally:
        loader.dispose()
    if not isinstance(header, dict):
        raise TypeError("expected a header mapping")
    return header, b"".join(rest[end + 1:])


def inspect(root, row, changed):
    relative = relative_path(row)
    path = root / relative
    out = {**row, "local_path": relative.as_posix(), "git_dirty": relative.as_posix() in changed}
    if not path.is_file():
        return {**out, "local": "missing"}
    if path.resolve() != path:
        return {**out, "local": "noncanonical path"}
    raw = path.read_bytes()
    try:
        header, body = carrier(raw)
        body.decode("utf-8")
    except (IndexError, TypeError, ValueError, yaml.YAMLError) as exc:
        return {**out, "local": "invalid carrier", "error": str(exc)}
    state = header.get("state") or header.get("State") or {}
    context = header.get("context") or header.get("Context") or {}
    relations = header.get("Relations") or {}
    container = header.get("container") or (header.get("structure") or {}).get("container") or {}
    local_family = header.get("atom_family") or "legacy"
    status = state.get("status") or state.get("Status")
    atom_id = header.get("atom_id") or header.get("Atom ID")
    if not isinstance(atom_id, str) or not re.match(re.escape(atom_id) + r"(?:[@-]|\.md$)", relative.name):
        return {**out, "local": "identity differs"}
    return {
        **out, "local": "archived" if status == "archived" else "present",
        "disk_family": local_family, "revision": state.get("version") or state.get("Version"),
        "status": status, "template": context.get("template") or context.get("Template"),
        "has_timestamp": "updated_at" in state or "Updated At" in state,
        "owner": container.get("component") or relations.get("IS_CONTAINED_BY"),
        "atom_parent": container.get("atom"), "sha256": hashlib.sha256(raw).hexdigest(),
        "body_sha256": hashlib.sha256(body).hexdigest(),
    }


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--scope", type=Path, required=True, help="JSON rows: path, filename, family, message")
    args = parser.parse_args()
    root = args.project_root.resolve(strict=True)
    if Path(git(root, "rev-parse", "--show-toplevel").strip()).resolve() != root:
        parser.error("project root must be the Git root")
    try:
        scope = json.loads(args.scope.read_text(encoding="utf-8"))
        if not isinstance(scope, list):
            raise TypeError("expected a list of staged path records")
        paths = [relative_path(row) for row in scope]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"invalid scope: {exc}")
    if len(set(paths)) != len(paths):
        parser.error("duplicate carrier in scope")
    changed = set(git(root, "diff", "--name-only", "-z", "HEAD", "--").split("\0"))
    changed.update(git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    rows = [inspect(root, row, changed) for row in scope]
    print(json.dumps({"git_head": git(root, "rev-parse", "HEAD").strip(),
                      "local_counts": Counter(row["local"] for row in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
