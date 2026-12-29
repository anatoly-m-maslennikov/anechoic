"""The shipped Canonical path dispatches only EP38 and EP39."""

import json
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import Mock

import test_registration
from test_project_watcher import _ControlledObserver, _IdleEmitter
from watchdog.events import FileModifiedEvent, FileMovedEvent

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)
from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210 import file_adapter__shared
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211 import (
    _registration,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_endpoints import (
    LoaderEndpoints,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._loader_wire import (
    dispatch,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    AtomicLoadReceipt,
    Change,
    CommitReceipt,
    Scope,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._watcher import (
    ProjectWatcher,
)


def test_ordinary_atomic_start_allows_next_batch_without_continuation(
    tmp_path, monkeypatch
):
    backend = _ControlledObserver(_IdleEmitter)
    monkeypatch.setattr(file_adapter__shared, "Observer", lambda: backend)
    watcher = ProjectWatcher("shared-watcher")
    root = tmp_path.resolve()
    scope = Scope("project", "runtime", "instance")
    statement = AdmissionContext(
        scope.project,
        scope.runtime,
        scope.instance_id,
        "db",
        "storage",
        "target",
        "load_anechoic",
        "single",
        original_component="C211",
    )
    batch = BatchAdmissionContext(
        **(vars(statement) | {"authority_ref": "batch"})
    )
    adapter = Mock(spec=C209Adapter, _server_instance="server")
    writer = Connection(
        "open",
        "db",
        "storage",
        scope.project,
        scope.runtime,
        scope.instance_id,
        "c211-writer",
        "RW",
        "C211",
        adapter,
    )
    program = test_registration._fixture_projection()
    project = replace(
        test_registration.RegistrationTests.project(
            root, scope, adapter, writer, statement, batch, "server"
        ),
        projection=program,
        startup_id="launch",
    )
    owner = _registration.ProjectRegistrations(watcher, _new_id=lambda: "next")
    endpoints = LoaderEndpoints((project,), owner)
    requests = []

    def stage(
        _adapter,
        writer,
        admission,
        request,
        *,
        projection_basis,
        checked_projection,
        startup_id,
        **_kw,
    ):
        retained = owner.registered(scope)
        assert retained is not None and retained.watch.admission is admission
        assert (projection_basis, checked_projection) == program.bind(
            project, request
        )
        assert startup_id == (
            "launch" if request.phase == "foreground" else None
        )
        requests.append(request)
        commits = tuple(
            CommitReceipt(
                writer.connection_id,
                f"{request.attempt_id}/{step}",
                f"commit-{step}",
            )
            for step in ("start", "stage")
        )
        return AtomicLoadReceipt(
            request, projection_basis, commits[-1], (), commits
        )

    monkeypatch.setattr(_registration, "_load_anechoic_atomic", stage)
    project_binding = json.loads(
        json.dumps(asdict(_registration.project_binding(project)))
    )

    def exchange(method, context):
        return json.loads(
            json.dumps(
                dispatch(
                    endpoints,
                    {
                        "method": method,
                        "folder": project.folder,
                        "context": context,
                    },
                )
            )
        )

    registration = {"project": project_binding, "attempt_id": "initial"}
    start = {
        **registration,
        "foreground_generation": "g0",
        "projection": program.identity,
    }
    try:
        reply = exchange("start_loaders", start)
        assert reply["registration"] == registration
        assert reply["staging"]["result"]["projection"] == program.identity
        assert [
            item["transaction_id"]
            for item in reply["staging"]["confirmed_effects"]
        ] == [
            "initial/start",
            "initial/stage",
        ]
        retained = owner.registered(scope)
        assert retained is not None
        assert (
            exchange("start_loaders", start)["error"]["code"]
            == "invalid_input"
        )
        assert (
            exchange("continue_startup", {})["error"]["code"]
            == "invalid_input"
        )
        assert len(requests) == 1

        control = Path(project.folder)
        a, b, c = (str(control / f"{name}.md") for name in "abc")
        declaration = project.admission.project_declaration
        assert declaration is not None
        backend.deliver(control, True, FileMovedEvent(a, b))
        backend.deliver(root, False, FileModifiedEvent(declaration))
        backend.deliver(control, True, FileMovedEvent(b, c))
        (following,) = owner.drain()
        assert following.registration is retained
        assert isinstance(following.outcome, _registration.PipelineReply)
        assert following.outcome.result is not None
        assert len(requests) == 2
        assert requests[1].previous_generation == "g0"
        assert requests[1].changes == (
            Change("removed", a),
            Change("changed", declaration),
            Change("renamed", b, c),
        )
        assert owner.drain() == ()
        stop = {
            "project": project_binding,
            "registered_by": "initial",
            "invocation_id": "done",
        }
        assert (
            exchange("stop_loaders", stop | {"registered_by": "other"})[
                "error"
            ]["code"]
            == "invalid_input"
        )
        assert exchange("stop_loaders", stop) == {"removal": stop}
        assert owner.registered(scope) is None
    finally:
        watcher.close()
