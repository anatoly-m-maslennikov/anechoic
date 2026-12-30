"""Validate the trusted association of host Project folders to Runtime roots."""

from pathlib import PurePosixPath
from unicodedata import category


def canonical_folder(path):
    return (
        isinstance(path, str)
        and path.startswith("/")
        and not path.startswith("//")
        and str(PurePosixPath(path)) == path
        and ".." not in PurePosixPath(path).parts
        and all(category(char) != "Cc" for char in path)
    )


def checked_project_folders(roots, folders):
    if (
        not isinstance(folders, dict)
        or set(folders) != set(roots)
        or not all(map(canonical_folder, folders))
        or not all(map(canonical_folder, folders.values()))
        or len(set(folders.values())) != len(folders)
    ):
        raise ValueError(
            "Expected one explicit mcp_project_folders host path per enabled Project"
        )
    return folders


def private_mcp_bindings(project_bindings, project_folders):
    roots = tuple(
        str(owner.admission.project_root) for owner, _ in project_bindings
    )
    folders = checked_project_folders(roots, project_folders)
    if len(set(roots)) != len(roots):
        raise ValueError("MCP requires distinct admitted Project roots")
    return {
        folders[root]: {
            "root": root,
            "instance": owner.admission.scope.instance_id,
            "token": token,
        }
        for root, (owner, token) in zip(roots, project_bindings, strict=True)
    }
