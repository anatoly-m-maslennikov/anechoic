"""Remember the C201 fixed-path database branch before startup dispatch."""

import os
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ..LIBRARIES.FILE_ADAPTER_C210.file_adapter__shared import (
    ProjectDatabaseFileIdentity,
    observe_fixed_project_database,
    open_regular,
)


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class ProjectDatabaseIntake:
    target: Path
    expected_file_identity: InstanceOf[ProjectDatabaseFileIdentity] | None

    @property
    def branch(self) -> Literal["existing", "fresh"]:
        return (
            "existing" if self.expected_file_identity is not None else "fresh"
        )


def prepare_fresh_database_directory(intake: ProjectDatabaseIntake) -> None:
    """Prepare only the fixed DB's parent; C202 alone creates the database."""
    if intake.branch != "fresh":
        raise ValueError(
            "Cannot prepare a database directory for retained startup"
        )
    parent = intake.target.parent
    try:
        descriptor = open_regular(parent, directory=True)
    except FileNotFoundError:
        root = parent.parent
        descriptor = (
            os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            if root == Path("/")
            else open_regular(root, directory=True)
        )
        try:
            os.mkdir(parent.name, mode=0o700, dir_fd=descriptor)
        finally:
            os.close(descriptor)
    else:
        os.close(descriptor)


def admit_project_database(project_root: Path) -> ProjectDatabaseIntake:
    """Select once for this startup; no database open, provisioning, or fallback."""
    target, expected_file_identity = observe_fixed_project_database(
        project_root
    )
    return ProjectDatabaseIntake(target, expected_file_identity)
