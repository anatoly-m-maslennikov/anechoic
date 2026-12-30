"""C201 supervision of admitted Project Runtime startup and shared services."""

from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack, contextmanager
from secrets import token_urlsafe
from typing import Protocol, TypeVar
from uuid import uuid4

from .project_discovery import (
    DEFAULT_MCP_PORT,
    ProjectSelection,
    discover_enabled_projects,
    discover_mcp_launch,
)


class ProjectScope(Protocol):
    @property
    def instance_id(self) -> str: ...


class ProjectAdmission(Protocol):
    @property
    def project_root(self) -> object: ...

    @property
    def control_root(self) -> object: ...

    @property
    def project_declaration(self) -> object: ...

    @property
    def database_path(self) -> object: ...

    @property
    def scope(self) -> ProjectScope: ...


class AdmittedProject(Protocol):
    @property
    def admission(self) -> ProjectAdmission: ...


class ProjectRuntime(AdmittedProject, Protocol):
    @property
    def readiness(self) -> object | None: ...

    def start(self) -> object: ...

    def bind_lifecycle(self) -> object: ...


ProjectOwner = TypeVar("ProjectOwner", bound=AdmittedProject)
Resident = TypeVar("Resident", bound=ProjectRuntime)
Database = TypeVar("Database")
ServiceLauncher = Callable[..., AbstractContextManager]


def check_project_bindings(selections, owners) -> None:
    """Require each issued Runtime to retain its exact discovered identity."""
    if len(selections) != len(owners):
        raise ValueError(
            "Every discovered Project requires one Runtime admission"
        )
    identities = {
        (selected.root, selected.control, selected.declaration)
        for selected in selections
    }
    if len(identities) != len(selections):
        raise ValueError("Enabled Projects require distinct exact identities")
    admissions = [owner.admission for owner in owners]
    for selected, admission in zip(selections, admissions, strict=True):
        if (
            admission.project_root,
            admission.control_root,
            admission.project_declaration,
        ) != (selected.root, selected.control, selected.declaration):
            raise ValueError(
                "Issued Runtime admission does not match the discovered Project"
            )
    if len({admission.database_path for admission in admissions}) != len(
        admissions
    ):
        raise ValueError("Enabled Projects require distinct databases")
    if len({admission.scope.instance_id for admission in admissions}) != len(
        admissions
    ):
        raise ValueError("Enabled Projects require distinct instances")


@contextmanager
def supervise_enabled_projects(
    settings_file,
    *,
    prepare_projects: Callable[
        [tuple[ProjectSelection, ...]],
        tuple[tuple[ProjectOwner, ...], AbstractContextManager[Database]],
    ],
    launch_residents: Callable[
        [tuple[ProjectOwner, ...]],
        AbstractContextManager[tuple[Resident, ...]],
    ],
    launch_services: ServiceLauncher,
    mcp_host="127.0.0.1",
    require_mcp_folders=False,
):
    """Complete each ordinary Project start before launching shared tools."""
    from .startup_diagnostics import startup_step

    run_id = uuid4().hex
    with startup_step("discover_projects", run_id):
        if require_mcp_folders:
            launch = discover_mcp_launch(settings_file)
            selections, mcp_port = launch.projects, launch.port
        else:
            selections = discover_enabled_projects(settings_file)
            mcp_port = DEFAULT_MCP_PORT
    with startup_step("admit_projects", run_id):
        owners, launch_database = prepare_projects(selections)
        check_project_bindings(selections, owners)
    if not owners:
        yield (), (), None, None
        return
    with ExitStack() as stack:
        with startup_step("start_database", run_id):
            database = stack.enter_context(launch_database)
        with startup_step("start_loader", run_id):
            residents = stack.enter_context(launch_residents(owners))
            check_project_bindings(selections, residents)
        tools = {}
        for ordinal, (selected, owner) in enumerate(
            zip(selections, residents, strict=True), 1
        ):
            with startup_step(
                "start_project",
                run_id,
                project_prefix=selected.prefix,
                project_ordinal=ordinal,
            ):
                owner.start()
                if owner.readiness is None:
                    raise RuntimeError("startup_owner_evidence_missing")
                tools[owner.admission.scope.instance_id] = (
                    owner.bind_lifecycle()
                )
        with startup_step("start_shared_services", run_id):
            bindings = tuple((owner, token_urlsafe(32)) for owner in residents)
            children = stack.enter_context(
                launch_services(
                    residents[0],
                    project_bindings=bindings,
                    project_folders={
                        str(selected.root): selected.host_folder
                        for selected in selections
                        if selected.host_folder is not None
                    },
                    mcp_host=mcp_host,
                    mcp_port=mcp_port,
                    tools=tools,
                )
            )
        yield residents, bindings, children, database
