"""Prepare and correlate the single loader across admitted packaged Projects."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING
from uuid import uuid4

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    DatabaseCallError,
    DatabaseNotDispatched,
    DatabaseUnavailable,
)

from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    IssuedStageWriter,
    ProjectionJob,
    PublishedLayout,
    StagingSelection,
    WireProjectionBinding,
    WireProjectionCommit,
    WireProjectionReply,
    publish_atoms_and_relations_from_evidence,
)
from . import _loader_replies
from ._c202_process import ServerUnavailable
from ._loader_launch import LoaderChild, launch_loader

if TYPE_CHECKING:
    from .packaged_admission import PackagedProject, _ResidentRetainedProject


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class ResidentForegroundStart:
    staging_reply: InstanceOf[_loader_replies.LoaderStart]
    projection_reply: InstanceOf[WireProjectionReply] | None


@dataclass(slots=True, config=ConfigDict(strict=True, extra="forbid"))
class ResidentStaging:
    child: InstanceOf[LoaderChild]
    binding: InstanceOf[dict[str, object]]
    writer_id: str
    attempt: str | None = None
    started: InstanceOf[_loader_replies.LoaderStart] | None = None
    removal_attempted: bool = False

    def require_alive(self) -> None:
        if self.child.process.poll() is not None:
            raise ServerUnavailable("Owned C211 child exited; no restart")

    def start(
        self,
        attempt: str,
        generation: str,
        *,
        projection: dict[str, str] | None = None,
        raw: _loader_replies.RawStart | None = None,
    ) -> _loader_replies.LoaderStart:
        if self.attempt is not None:
            raise RuntimeError("Project loader registration is single-use")
        if raw is not None and projection is not None:
            raise ValueError(
                "Raw staging cannot use the combined projection grant"
            )
        self.attempt = attempt
        args = (
            self.child.address,
            self.binding,
            attempt,
            generation,
            self.writer_id,
        )
        if raw is not None:
            self.started = _loader_replies.start_loaders(*args, raw=raw)
        elif projection is not None:
            self.started = _loader_replies.start_loaders(
                *args, projection=projection
            )
        else:
            self.started = _loader_replies.start_loaders(*args)
        return self.started

    def stop(self, invocation: str) -> _loader_replies.LoaderStop | None:
        """Attempt removal at most once and skip it if start never dispatched."""
        if self.attempt is None:
            return None
        if self.removal_attempted:
            raise RuntimeError(
                "Project loader removal has already been attempted"
            )
        self.removal_attempted = True
        started = self.started
        if started is not None and started.not_dispatched:
            return None
        if started is None or started.registration != {
            "project": self.binding,
            "attempt_id": self.attempt,
        }:
            return _loader_replies.LoaderStop(
                None, {"code": "stop_outcome_unknown"}
            )
        return _loader_replies.stop_loaders(
            self.child.address, self.binding, self.attempt, invocation
        )


def _matches_resident_publication(
    result, job, selection, commit, writer_id, retained_layout
):
    receipt = result.database_commit
    return (
        result.job == job
        and result.selection == selection
        and vars(result.staging_commit) == commit
        and result.generation == f"{job.job_id}/atoms"
        and (retained_layout is None or result.layout == retained_layout)
        and receipt.connection_id == writer_id
        and receipt.transaction_id == f"{job.job_id}/projection"
        and bool(receipt.commit_id.strip())
    )


class ResidentProject:
    """Initial-only packaged Project owner; not a service supervisor adapter."""

    def __init__(
        self,
        owner: PackagedProject | _ResidentRetainedProject,
        staging: ResidentStaging,
        retained_layout: PublishedLayout | None,
    ):
        self._owner = owner
        self.staging = staging
        self._retained_layout = retained_layout
        self._lifecycle = RLock()
        self._stop_requested = False
        self._stopped = False
        self._ready: WireProjectionCommit | None = None
        self._removal: _loader_replies.LoaderStop | None = None
        self.uncertain = False
        self.reserved_projection: ProjectionJob | None = None

    def _alive(self):
        self._owner._alive()
        self.staging.require_alive()

    @property
    def admission(self):
        return self._owner.admission

    @property
    def committed_model_image(self):
        with self._lifecycle:
            if self.readiness is None:
                raise ValueError("Project has no Ready Model package")
            return self._owner._projection.image

    @property
    def readiness(self) -> WireProjectionCommit | None:
        with self._lifecycle:
            if self._stop_requested:
                return None
            try:
                self._alive()
            except ServerUnavailable:
                return None
            return self._ready

    def start(self) -> ResidentForegroundStart:
        """Settle only the initial publication on the isolated packaged host.

        Use the fresh admission instance even on reopen: C211 attempt and
        generation keys persist in the database across runs.
        """
        with self._lifecycle:
            if self._stop_requested:
                raise RuntimeError("No active resident C211 binding")
            self._alive()
            instance = self._owner.admission.scope.instance_id
            attempt, generation = f"start-{instance}", f"generation-{instance}"
            started = self.staging.start(attempt, generation)
            if started.stage is None:
                self.uncertain = started.registration_settlement == "unknown"
                return ResidentForegroundStart(started, None)
            reply = self._publish_resident_foreground(
                attempt,
                generation,
                started.stage["database_commit"],
                started.confirmed_effects,
            )
            return ResidentForegroundStart(started, reply)

    def _publish_resident_foreground(
        self, attempt, generation, commit, effects
    ):
        self._alive()
        config, admission = self._owner._projection, self._owner.admission
        scope = admission.scope
        selection = StagingSelection(
            scope.project,
            scope.runtime,
            scope.instance_id,
            attempt,
            generation,
        )
        issued_writer = IssuedStageWriter(
            self.staging.writer_id,
            admission.database_path,
            admission.writer.storage_id,
            admission.server_instance,
        )
        job = replace(
            config.job,
            job_id=f"{config.job.job_id}-{attempt}",
            manifest=self._owner._selection.manifest_sha256,
        )
        ro, rw = (
            self._owner._adapter(config.read_open),
            self._owner._adapter(config.write_open),
        )
        try:
            binding = WireProjectionBinding(
                admission.database_path,
                ro,
                ro.open_read(f"{job.job_id}/open-ro"),
                rw,
                rw.open_write(f"{job.job_id}/open-rw"),
                config.read,
                config.publish,
                config.fixture_component,
                project_declaration=str(self._owner._selection.declaration),
            )
        except (
            DatabaseCallError,
            DatabaseNotDispatched,
            DatabaseUnavailable,
            ValueError,
        ) as error:
            return WireProjectionReply(error=str(error))
        self.reserved_projection = job
        try:
            reply = publish_atoms_and_relations_from_evidence(
                binding,
                job,
                selection,
                config.image,
                issued_writer=issued_writer,
                database_commit=commit,
                confirmed_effects=effects,
                retained_layout=self._retained_layout,
            )
        except BaseException:
            self.uncertain = True
            raise
        result = reply.result
        if reply.is_unknown or (
            result is not None
            and not _matches_resident_publication(
                result,
                job,
                selection,
                commit,
                binding.writer.connection_id,
                self._retained_layout,
            )
        ):
            self.uncertain = True
            return (
                reply
                if reply.is_unknown
                else WireProjectionReply(
                    error="uncorrelated_projection", is_unknown=True
                )
            )
        self.reserved_projection = None
        if result is not None:
            self._alive()
            self._ready = result
        return reply

    def stop(self) -> _loader_replies.LoaderStop | None:
        with self._lifecycle:
            if self._stop_requested:
                return self._removal
            self._stop_requested = True
            self._ready = None
            try:
                removal = self.staging.stop(f"stop-{uuid4().hex}")
                if removal is not None and removal.removal is None:
                    self.uncertain = True
                    self._removal = removal
                    return removal
                self._owner.stop()
            except Exception:
                self.uncertain = True
                self._removal = _loader_replies.LoaderStop(
                    None, {"code": "stop_outcome_unknown"}
                )
                raise
            self._removal = removal
            self._stopped = True
            return self._removal


def _binding(
    owner: PackagedProject | _ResidentRetainedProject,
    row: dict,
    watcher_id: str,
) -> dict:
    issued = owner.admission.writer
    return {
        "scope": {
            "project": issued.project,
            "runtime": issued.runtime,
            "instance_id": issued.instance_id,
        },
        "anechoic_folder": row["folder"],
        "manifest": row["manifest"],
        "database": issued.database,
        "storage_id": issued.storage_id,
        "server_instance": owner.admission.server_instance,
        "watcher_id": watcher_id,
        "anechoic_roots": row["roots"],
        "project_declaration": row["project_declaration"],
    }


@contextmanager
def start_resident_staging(
    owners: tuple[PackagedProject | _ResidentRetainedProject, ...],
    address: Path,
) -> Iterator[tuple[ResidentProject, ...]]:
    """Settle each admitted basis before launching the single shared C211.

    Owners start and publish individually within this scope. Remaining owners
    stop before the shared child exits, including when startup fails.
    """
    if not owners:
        raise ValueError("A resident staging launch needs admitted Projects")
    database_bindings = {
        (owner.admission.socket_path, owner.admission.server_instance)
        for owner in owners
    }
    if len(database_bindings) != 1:
        raise ValueError(
            "Resident staging requires the same admitted C202 server"
        )
    ((socket, server),) = database_bindings
    prepared = [owner.prepare_resident_loader() for owner in owners]
    rows = [row for row, _ in prepared]
    watcher_id = uuid4().hex
    roster = {
        "launch_id": uuid4().hex,
        "watcher_id": watcher_id,
        "server_instance": server,
        "c202_socket": str(socket),
        "projects": rows,
    }
    with launch_loader(address, roster) as child, ExitStack() as projects:
        residents = []
        for owner, (row, layout), writer_id in zip(
            owners, prepared, child.writer_ids, strict=True
        ):
            session = ResidentStaging(
                child, _binding(owner, row, watcher_id), writer_id
            )
            project = ResidentProject(owner, session, layout)
            projects.callback(project.stop)
            residents.append(project)
        yield tuple(residents)
