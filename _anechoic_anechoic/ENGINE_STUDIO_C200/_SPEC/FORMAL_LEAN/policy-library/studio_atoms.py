"""Select Studio source Atoms by their declared lifecycle status."""
import os
import re
import sys
from pathlib import Path


STUDIO = Path(__file__).resolve().parents[3]
STATUS = re.compile(r"^  status: ([a-z_]+)$", re.MULTILINE | re.IGNORECASE)
ATOM_ID = re.compile(r"^(AN-S-\d+)(?:@\d+-draft)?-", re.ASCII)
REF = re.compile(r"(AN-S-[0-9]+)@([1-9][0-9]*)")
HEADER_ID = re.compile(r"^(?:atom_id|Atom ID): (AN-S-[0-9]+)$", re.M)
VERSION = re.compile(r"^  (?:version|Version): ([1-9][0-9]*)$", re.M)
RELATIONS = re.compile(r"^(?:relations|Relations):[ \t]*\n((?: +[^\n]*\n?)*)", re.M)
REPLACEMENT = re.compile(r"^  IS_REPLACEMENT_FOR:(.*(?:\n +-[^\n]*)*)$", re.M)

# Opt-in review fixture, not a registration or lifecycle change.
DELIVERY_READY = (
    ("AN-S-5313@8", "AN-S-5313@7"),
    ("AN-S-5317@6", "AN-S-5317@5"),
    ("AN-S-5371@4", "AN-S-5371@3"),
    ("AN-S-5378@4", "AN-S-5378@3"),
)


def include_drafts():
    return os.environ.get("ANECHOIC_STUDIO_INCLUDE_DRAFTS") == "1"


def frontmatter(path):
    header, closing, _ = path.read_text().partition("\n---\n")
    return header if closing and header.startswith("---\n") else ""


def status(path):
    matches = STATUS.findall(frontmatter(path))
    return matches[0].lower() if len(matches) == 1 else None


def selected(path):
    revision_status = status(path)
    return revision_status == "active" or (include_drafts() and revision_status == "draft")


def atoms(root=STUDIO):
    return sorted(path for path in root.rglob("AN-S-*.md")
                  if not {"02_ready", "09_archived"}.intersection(path.relative_to(root).parts)
                  and selected(path))


def revision(path, header):
    identifiers = HEADER_ID.findall(header)
    versions = VERSION.findall(header)
    if len(identifiers) != 1 or len(versions) != 1 or not path.name.startswith(identifiers[0] + "-"):
        raise ValueError(f"{path}: expected one exact header revision and an unversioned basename")
    return f"{identifiers[0]}@{versions[0]}"


def ready_review_atoms(root, replacements):
    """Select explicit same-ID Ready replacements over the strictly Active set."""
    if include_drafts():
        raise ValueError("Ready review cannot be combined with Draft authoring review")
    requested = replacement_pairs(replacements)
    active_atoms = atoms(root)
    ready_atoms = [ready_candidate(path) for path in sorted(root.rglob("02_ready/AN-S-*.md"))
                   if not {"01_draft", "09_archived"}.intersection(path.relative_to(root).parts)]
    overlay = dict(exact_replacement(identifier, pair, active_atoms, ready_atoms)
                   for identifier, pair in requested.items())
    return sorted(overlay.get(path, path) for path in active_atoms)


def replacement_pairs(replacements):
    requested = {}
    for ready_ref, active_ref in replacements:
        ready, active = REF.fullmatch(ready_ref), REF.fullmatch(active_ref)
        if not ready or not active or ready[1] != active[1] or int(ready[2]) <= int(active[2]):
            raise ValueError(f"invalid same-ID Ready replacement: {ready_ref} -> {active_ref}")
        if active[1] in requested:
            raise ValueError(f"{active[1]}: conflicting Ready selections")
        requested[active[1]] = (ready_ref, active_ref)
    if not requested:
        raise ValueError("Ready review requires explicit replacement pairs")

    return requested


def ready_candidate(path):
    header = frontmatter(path)
    relations = [target for block in RELATIONS.findall(header) for target in REPLACEMENT.findall(block)]
    claims = re.findall(r"AN-S-[0-9]+@[1-9][0-9]*", "\n".join(relations))
    return path, header, relations, claims


def exact_replacement(identifier, pair, active_atoms, ready_atoms):
    ready_ref, active_ref = pair
    active_paths = [path for path in active_atoms if path.name.startswith(identifier + "-")]
    if len(active_paths) != 1 or revision(active_paths[0], frontmatter(active_paths[0])) != active_ref:
        raise ValueError(f"{active_ref}: expected one exact current Active predecessor")
    candidates = [row for row in ready_atoms if row[0].name.startswith(identifier + "-") or active_ref in row[3]]
    if len(candidates) != 1:
        raise ValueError(f"{ready_ref}: expected one Ready carrier claiming {active_ref}, found {len(candidates)}")
    path, header, relations, _ = candidates[0]
    if [value.lower() for value in STATUS.findall(header)] != ["ready"] or revision(path, header) != ready_ref:
        raise ValueError(f"{path}: expected exact Ready revision {ready_ref}")
    active_path = active_paths[0]
    if path.name != active_path.name or path.parent.parent != active_path.parent.parent:
        raise ValueError(f"{path}: Ready carrier is unrelated to the Active carrier location")
    if len(relations) != 1 or not re.fullmatch(r"\n +- +" + re.escape(active_ref), relations[0]):
        raise ValueError(f"{path}: expected IS_REPLACEMENT_FOR to name only {active_ref}")
    return active_path, path


def by_id(root, identifiers, *, required=True):
    matches = {identifier: [] for identifier in identifiers}
    for path in atoms(root):
        name = ATOM_ID.match(path.name)
        if name and name[1] in matches:
            matches[name[1]].append(path)
    for identifier, paths in matches.items():
        if len(paths) > 1 or (required and not paths):
            raise ValueError(f"{identifier}: expected one selected Studio Spec, found {len(paths)}")
    return [path for paths in matches.values() for path in paths]


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for path in by_id(root, sys.argv[2:]):
        print(path)
