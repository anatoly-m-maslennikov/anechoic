"""Direct fake coverage for C201 Project Runtime supervision boundaries."""

from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import cast
from unittest import TestCase
from unittest.mock import patch

from pydantic import BaseModel

from .._startup_marker import ForegroundSelection, ObservedForeground
from ..project_discovery import ProjectSelection
from ..project_runtime_supervision import (
    ProjectRuntime,
    supervise_enabled_projects,
)


class _ProjectScope(BaseModel):
    instance_id: str


class _ProjectAdmission(BaseModel):
    project_root: Path
    control_root: Path
    project_declaration: Path
    database_path: Path
    socket_path: Path
    server_instance: str
    scope: _ProjectScope


class FakeProject:
    def __init__(self, selected, instance, events, *, ready=True):
        self.admission = _ProjectAdmission(
            project_root=selected.root,
            control_root=selected.control,
            project_declaration=selected.declaration,
            database_path=Path(f"/private/{instance}.duckdb"),
            socket_path=Path(f"/private/{instance}.sock"),
            server_instance=f"server-{instance}",
            scope=_ProjectScope(instance_id=instance),
        )
        self.readiness = object() if ready else None
        self._events = events
        self.instance = instance

    def start(self):
        self._events.append(("start", self.instance))
        return ObservedForeground(
            ForegroundSelection(
                "project",
                "runtime",
                self.instance,
                "db",
                "storage",
                "server",
                "startup",
                "attempt",
                "generation",
                "model",
                "artifact",
            )
        )

    def bind_lifecycle(self):
        return object()

    def stop(self):
        self._events.append(("stop", self.instance))


@contextmanager
def residents(owners):
    try:
        yield owners
    finally:
        for owner in reversed(owners):
            owner.stop()


def selected(name):
    root = Path(f"/Projects/{name}")
    return ProjectSelection(
        root,
        root / "_anechoic_project",
        root / "project.md",
        name,
        "AN",
        "0" * 64,
    )


class ProjectRuntimeSupervisionTests(TestCase):
    def test_projects_settle_before_one_shared_launch_and_stop_in_reverse(
        self,
    ):
        events = []
        selections = (selected("one"), selected("two"))
        owners = tuple(
            FakeProject(selection, f"instance-{index}", events)
            for index, selection in enumerate(selections, 1)
        )

        @contextmanager
        def database():
            events.append(("database_ready",))
            try:
                yield "database"
            finally:
                events.append(("stop_database",))

        def prepare(selected_projects):
            self.assertEqual(selected_projects, selections)
            events.append(("admit_all",))
            return tuple(
                cast(ProjectRuntime, owner) for owner in owners
            ), database()

        @contextmanager
        def launch(owner, **kwargs):
            events.append(
                (
                    "launch",
                    owner.instance,
                    tuple(
                        project.instance
                        for project, _ in kwargs["project_bindings"]
                    ),
                )
            )
            yield ("backend", "mcp")

        with (
            patch(
                "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201."
                "project_runtime_supervision.discover_enabled_projects",
                return_value=selections,
            ),
            supervise_enabled_projects(
                object(),
                prepare_projects=prepare,
                launch_residents=residents,
                launch_services=launch,
            ) as (returned, bindings, children, server),
        ):
            self.assertEqual(returned, owners)
            self.assertEqual(len(bindings), 2)
            self.assertEqual(children, ("backend", "mcp"))
            self.assertEqual(server, "database")
            self.assertEqual(
                events,
                [
                    ("admit_all",),
                    ("database_ready",),
                    ("start", "instance-1"),
                    ("start", "instance-2"),
                    ("launch", "instance-1", ("instance-1", "instance-2")),
                ],
            )
        self.assertEqual(
            events[-3:],
            [
                ("stop", "instance-2"),
                ("stop", "instance-1"),
                ("stop_database",),
            ],
        )

    def test_foreground_without_ready_never_launches_shared_services(self):
        events = []
        selection = selected("one")
        owner = FakeProject(selection, "instance-1", events, ready=False)

        with (
            patch(
                "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201."
                "project_runtime_supervision.discover_enabled_projects",
                return_value=(selection,),
            ),
            self.assertRaisesRegex(
                RuntimeError, "startup_owner_evidence_missing"
            ),
            supervise_enabled_projects(
                object(),
                prepare_projects=lambda _selections: (
                    (cast(ProjectRuntime, owner),),
                    nullcontext(),
                ),
                launch_residents=residents,
                launch_services=lambda *_args, **_kwargs: self.fail(
                    "must not launch"
                ),
            ),
        ):
            self.fail("refused settlement entered the context")
        self.assertEqual(
            events, [("start", "instance-1"), ("stop", "instance-1")]
        )
