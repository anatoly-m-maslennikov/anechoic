"""Canonical path and identifier checks for the admitted Project."""

from pathlib import Path


def identifier(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value == value.strip()
        and "/" not in value
        and "\\" not in value
        and "\x00" not in value
    )


def canonical_directory(path):
    return (
        path.is_absolute()
        and ".." not in path.parts
        and path.resolve(strict=True) == path
        and path.is_dir()
    )


def verify_project_declaration(project_root, control_root, path):
    if path is not None and (
        not isinstance(path, Path)
        or path.parent != project_root
        or path.is_relative_to(control_root)
        or path.suffix != ".md"
        or "-PROJECT_DECLARATION--" not in path.name
        or path.is_symlink()
        or not path.is_file()
        or path.resolve(strict=True) != path
    ):
        raise ValueError(
            "Expected one canonical Project Declaration file beside the control directory"
        )
