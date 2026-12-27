"""Bind an explicit Ready delivery review to exact source bytes (never activation)."""
import hashlib
import json
import sys
from pathlib import Path

from studio_atoms import (
    DELIVERY_READY,
    STUDIO,
    atoms,
    frontmatter,
    ready_review_atoms,
    revision,
    status,
)

REGISTRATION = Path(__file__).resolve().parent.parent / "REGISTRATION.json"


def digest(source):
    return hashlib.sha256(source).hexdigest()


def selection(studio=STUDIO):
    return ready_review_atoms(studio, DELIVERY_READY)


def registration_view(studio=STUDIO, registration=REGISTRATION):
    original = registration.read_bytes()
    registry = json.loads(original)
    active_paths = atoms(studio)
    base = {revision(path, frontmatter(path)): path for path in active_paths}
    effective = {revision(path, frontmatter(path)): path for path in selection(studio)}
    if len(base) != len(active_paths) or len(effective) != len(base):
        raise ValueError("Duplicate or incomplete Ready review revisions")
    repo = studio.parents[1]
    pairs = {active: (ready, base[active].relative_to(repo).as_posix(),
                      effective[ready].relative_to(repo).as_posix()) for ready, active in DELIVERY_READY}
    seen = set()
    for group in ("components", "entries"):
        for entry in registry[group]:
            ref = entry.get("ref")
            path = entry.get("path")
            hits = [active for active, (_, old, _) in pairs.items() if ref == active or path == old]
            if not hits:
                continue
            active, = hits
            ready, old, new = pairs[active]
            if ref != active or path != old or active in seen:
                raise ValueError(f"Registration must name one exact predecessor: {active} ({old})")
            seen.add(active)
            entry.update(ref=ready, path=new)
    if seen != pairs.keys():
        raise ValueError(f"Missing exact registration predecessors: {sorted(pairs.keys() - seen)}")
    records = [{"ref": ref, "path": path.relative_to(repo).as_posix(), "status": status(path),
                "sha256": digest(path.read_bytes())} for ref, path in sorted(effective.items())]
    return original, registry, records


def write_review(directory, studio=STUDIO, registration=REGISTRATION):
    original, registry, records = registration_view(studio, registration)
    view = (json.dumps(registry, indent=2) + "\n").encode()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "ready-registration.json"
    target.write_bytes(view)
    manifest = {"baseline_registration_sha256": digest(original), "registration_sha256": digest(view),
                "effective_atoms": records}
    (directory / "ready-inputs.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return target


def review_paths(directory):
    manifest = json.loads((directory / "ready-inputs.json").read_bytes())
    return [STUDIO.parents[1] / row["path"] for row in manifest["effective_atoms"]]


def check_review(directory):
    manifest = json.loads((directory / "ready-inputs.json").read_bytes())
    original, registry, records = registration_view()
    view = (directory / "ready-registration.json").read_bytes()
    if (digest(original) != manifest["baseline_registration_sha256"] or
            digest(view) != manifest["registration_sha256"] or json.loads(view) != registry or
            records != manifest["effective_atoms"]):
        raise ValueError("Ready review inputs or registration changed during verification")


if __name__ == "__main__":
    command, directory, *args = sys.argv[1:]
    if command == "prepare" and not args:
        print(write_review(Path(directory)))
    elif command == "check" and not args:
        check_review(Path(directory))
    elif command == "atom" and len(args) == 1:
        paths = [path for path in review_paths(Path(directory)) if path.name.startswith(args[0] + "-")]
        if len(paths) != 1:
            raise SystemExit(f"{args[0]}: expected one path in Ready review, found {len(paths)}")
        print(paths[0])
    else:
        raise SystemExit(f"Unknown Ready review action: {command}")
