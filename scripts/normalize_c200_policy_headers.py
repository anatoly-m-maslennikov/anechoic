"""Normalize the four audited C200 policies for C217 without touching timestamps."""
import argparse
import hashlib
import json
from pathlib import Path

import yaml
from audit_mrt_repairs import carrier, git, relative_path

POLICY_IDS = frozenset({"AN-S-5847", "AN-S-5850", "AN-S-5927", "AN-S-5928"})


def migration(row, root):
    relative = relative_path(row)
    if relative.parent != Path("_anechoic_anechoic/ENGINE_STUDIO_C200/_SWE"):
        raise ValueError(f"not in the C200 policy directory: {relative}")
    path = root / relative
    if path.resolve(strict=True) != path:
        raise ValueError(f"not a canonical path: {relative}")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError(f"changed since audit: {relative}")
    header, body = carrier(raw)
    atom_id = header.get("Atom ID")
    state = header.get("State", {})
    context = header.get("Context", {})
    relations = header.get("Relations", {}).copy()
    if (
        atom_id not in POLICY_IDS or header.get("Atom Family") != "SPEC"
        or set(header) != {"Atom Family", "Atom ID", "Context", "Relations", "State"}
        or context != {"Template": "policy", "Specification": {"Tier": 2, "Viewpoint": "SWE"}}
        or set(state) != {"Status", "Version"} or state["Status"] != "active"
        or type(state["Version"]) is not int or state["Version"] != row["revision"]
        or relations.pop("IS_CONTAINED_BY", None) != "C200"
        or set(relations) - {"IS_REPLACEMENT_FOR"}
    ):
        raise ValueError(f"unexpected legacy header: {relative}")
    if any(line.lstrip().startswith(b"#") for line in raw[:len(raw) - len(body)].splitlines()):
        raise ValueError(f"header has comments: {relative}")
    if not raw.startswith(b"---\n"):
        raise ValueError(f"not a plain LF header: {relative}")
    normalized = {
        "atom_family": "SPEC", "atom_id": atom_id,
        "container": {"component": "C200"}, "tier": 2,
        "context": {"template": "policy", "viewpoint": "SWE"},
    }
    if relations:
        normalized["relations"] = relations
    normalized["state"] = {"status": state["Status"], "version": state["Version"]}
    result = b"---\n" + yaml.safe_dump(normalized, sort_keys=False).encode() + b"---\n" + body
    assert carrier(result) == (normalized, body)
    return atom_id, path, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        root = args.project_root.resolve(strict=True)
        if Path(git(root, "rev-parse", "--show-toplevel").strip()).resolve() != root:
            raise ValueError("project root must be the Git root")
        rows = json.loads(args.audit.read_text(encoding="utf-8"))["rows"]
        targets = [row for row in rows if row.get("owner") == "C200" and row.get("family") == "legacy"
                   and any(row["filename"].startswith(atom_id + "-") for atom_id in POLICY_IDS)]
        changes = [migration(row, root) for row in targets]
        if len(changes) != len(POLICY_IDS) or {value[0] for value in changes} != POLICY_IDS:
            raise ValueError("audit must contain the exact four C200 policies")
        for _, path, _ in changes:
            relative = path.relative_to(root).as_posix()
            git(root, "ls-files", "--error-unmatch", "--", relative)
            if git(root, "status", "--porcelain", "--", relative):
                raise ValueError(f"commit pending edits before applying: {relative}")
        for _, path, result in changes:
            if args.apply:
                path.write_bytes(result)
            print(path.relative_to(root))
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
