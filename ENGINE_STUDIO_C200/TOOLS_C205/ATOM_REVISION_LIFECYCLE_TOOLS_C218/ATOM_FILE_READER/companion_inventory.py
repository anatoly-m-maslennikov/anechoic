"""Inventory the files in a selected carrier's companion directory."""

import os
from pathlib import Path

from ....LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import open_regular


def enclosing_carrier(reader, child_path, owner_id):
    prefixes = (owner_id + "-", owner_id + "@")
    for folder in child_path.parents:
        if folder == reader.root:
            break
        if not folder.name.startswith(prefixes):
            continue
        try:
            parent = reader.read(folder.with_name(folder.name + ".md"))
        except FileNotFoundError:
            continue
        if parent.header.get("atom_id") == owner_id:
            return parent
    return None


def companion_files(directory, atom_filename):
    root = Path(directory).absolute()
    result = []
    scan = [root]
    while scan:
        path = scan.pop()
        try:
            descriptor = open_regular(path, directory=True)
        except FileNotFoundError:
            if path != root:
                raise
            return []
        try:
            with os.scandir(descriptor) as entries:
                for entry in entries:
                    child = path / entry.name
                    if entry.is_dir(follow_symlinks=False):
                        scan.append(child)
                    elif entry.is_file(follow_symlinks=False):
                        result.append(
                            (child, bool(atom_filename.fullmatch(entry.name)))
                        )
                    else:
                        raise ValueError(
                            f"Unsupported companion entry: {child}"
                        )
        finally:
            os.close(descriptor)
    return sorted(result, key=lambda item: (len(item[0].parts), item[0]))
