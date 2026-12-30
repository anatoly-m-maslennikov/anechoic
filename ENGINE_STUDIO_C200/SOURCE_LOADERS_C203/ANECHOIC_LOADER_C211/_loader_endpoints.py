"""C211 owner handlers for the existing C203 loader registration calls."""

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ._registration import (
    AdmittedProject,
    ForegroundStart,
    ProjectRegistrations,
    Removal,
    project_binding,
)
from ._types import ProjectBinding

_RECORD_CONFIG = ConfigDict(strict=True, extra="forbid")


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class StartExpectation:
    project: ProjectBinding
    attempt_id: str
    foreground_generation: str


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class AtomicStartExpectation(StartExpectation):
    projection: dict[str, str]


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class RawStartExpectation(StartExpectation):
    previous_generation: str | None


@dataclass(frozen=True, slots=True, config=_RECORD_CONFIG)
class RemovalEvidence:
    project: ProjectBinding
    registered_by: str
    invocation_id: str


class LoaderEndpoints:
    """C211 keeps its admission roster independently of the IPC requests."""

    def __init__(
        self,
        admitted: tuple[AdmittedProject, ...],
        registrations: ProjectRegistrations,
    ) -> None:
        self._projects = {project.folder: project for project in admitted}
        if len(self._projects) != len(admitted) or len(
            {project.admission.scope for project in admitted}
        ) != len(admitted):
            raise ValueError("Duplicate Project in the admitted C211 roster")
        self._registrations = registrations

    def _project(
        self, folder: str, binding: ProjectBinding
    ) -> AdmittedProject:
        project = self._projects.get(folder)
        if project is None or project_binding(project) != binding:
            raise ValueError(
                "Loader call does not match the admitted Project binding"
            )
        return project

    def start_loaders(
        self, folder: str, expected: StartExpectation
    ) -> ForegroundStart:
        project = self._project(folder, expected.project)
        admitted_projection = (
            None if project.projection is None else project.projection.identity
        )
        projection = (
            expected.projection
            if isinstance(expected, AtomicStartExpectation)
            else None
        )
        if projection != admitted_projection:
            raise ValueError(
                "Loader start does not match the admitted C217 program"
            )
        if isinstance(expected, RawStartExpectation) != (
            project.checkpoint_reader is not None
        ):
            raise ValueError(
                "Loader start mode does not match the admitted C211 checkpoint grant"
            )
        args = (project, expected.attempt_id, expected.foreground_generation)
        if isinstance(expected, RawStartExpectation):
            return self._registrations.start(
                *args,
                pin_predecessor=True,
                expected_previous=expected.previous_generation,
            )
        return self._registrations.start(*args)

    def confirmed_registration(self, folder: str, expected: StartExpectation):
        project = self._project(folder, expected.project)
        retained = self._registrations.registered(project.admission.scope)
        if (
            retained is not None
            and retained.project is project
            and retained.attempt_id == expected.attempt_id
        ):
            return retained
        return None

    def stop_loaders(self, folder: str, request: RemovalEvidence) -> Removal:
        project = self._project(folder, request.project)
        retained = self._registrations.registered(project.admission.scope)
        if (
            retained is None
            or retained.project is not project
            or retained.attempt_id != request.registered_by
        ):
            raise ValueError(
                "Loader stop does not match the retained registration"
            )
        return self._registrations.remove(retained, request.invocation_id)
