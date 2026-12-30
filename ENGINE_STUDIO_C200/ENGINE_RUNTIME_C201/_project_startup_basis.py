"""Engine Runtime's database preparation and admitted projection inputs."""

from abc import ABC, abstractmethod
from threading import RLock
from typing import Generic, TypeVar
from uuid import uuid4

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ..LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)
from ..LIBRARIES.schema_setup.schema_setup__shared import (
    OWNED_TABLES,
    RAW_PUBLICATION_TABLES,
    OwnerSetupReceipt,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
    ProjectionJob,
)
from ._live_admission import _AdapterCredential, _AdmissionChecks

Admission = TypeVar("Admission", bound=_AdmissionChecks)


class StartupUncertain(RuntimeError):
    """A provision may have committed; no automatic reopen/retry is safe."""


@dataclass(
    frozen=True,
    config=ConfigDict(
        strict=True, extra="forbid", arbitrary_types_allowed=True
    ),
)
class ProjectionStartup:
    job: InstanceOf[ProjectionJob]
    image: InstanceOf[ImageBasis]
    read_open: AdmissionContext
    write_open: AdmissionContext
    read: AdmissionContext
    publish: BatchAdmissionContext
    fixture_component: str

    def verify(self, admission):
        selected = (self.read_open, self.write_open, self.read, self.publish)
        expected = (
            "open_read",
            "open_write",
            "read_sql",
            "publish_atoms_and_relations",
        )
        scope_keys = (
            "project",
            "runtime",
            "instance_id",
            "database",
            "storage_id",
            "target",
        )
        for context, operation in zip(selected, expected, strict=True):
            if (
                context.original_component != "C217"
                or context.operation != operation
                or any(
                    getattr(context, key) != getattr(admission.writer, key)
                    for key in scope_keys
                )
            ):
                raise ValueError("Foreign C217 scope or publication grant")
        if (
            type(self.publish) is not BatchAdmissionContext
            or any(type(ctx) is not AdmissionContext for ctx in selected[:3])
            or len({ctx.authority_ref for ctx in selected}) != len(selected)
        ):
            raise ValueError(
                "C217 requires separately issued read and publication authorities"
            )


class ProjectDatabaseSetup(ABC, Generic[Admission]):
    """Prepare the admitted database before any Loader call."""

    def __init__(self, admission: Admission, *, raw_publication: bool = False):
        admission.verify()
        self._loader_tables = (
            RAW_PUBLICATION_TABLES if raw_publication else OWNED_TABLES
        )["C211"]
        self.admission = admission
        self._started = False
        self._stopped = False
        self._lifecycle = RLock()
        self.uncertain = False

    def _adapter(self, context):
        selected = self.admission
        credential = _AdapterCredential(
            socket_path=selected.socket_path,
            instance_id=selected.scope.instance_id,
            component="C209",
            token=selected.c209_bearer,
            operations=(
                "create_database",
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        )
        return C209Adapter(
            selected.socket_path,
            context,
            credential=credential,
            server_instance=selected.server_instance,
        )

    @abstractmethod
    def _alive(self) -> None:
        """Raise if the bound server is unavailable."""

    def _install_loader_catalog(self, adapter, writer, mode):
        invocation = "loader-setup-" + uuid4().hex
        install = self.admission.catalog
        if not callable(install):
            raise RuntimeError("C211 catalog installer was not admitted")
        settled = install(adapter, writer, mode, invocation)
        if (
            not isinstance(settled, OwnerSetupReceipt)
            or settled.owner != "C211"
            or settled.basis != self.admission.catalog_basis
            or settled.writer != writer
            or settled.writer.original_component != "C211"
            or set(settled.tables) != self._loader_tables
            or len(settled.tables) != len(self._loader_tables)
            or settled.transaction_id != f"{invocation}/schema"
            or not settled.commit_id
        ):
            raise RuntimeError(
                "C211 catalog setup did not return the expected owner receipt"
            )
        return settled

    def _prepare_database_for_loader(
        self, mode
    ) -> tuple[C209Adapter, Connection]:
        selected = self.admission
        self._alive()
        if mode == "fresh":
            self._adapter(selected.create).provision_database(
                "create-" + uuid4().hex
            )
        self._alive()
        writer_adapter = self._adapter(selected.writer)
        writer = writer_adapter.open_write("writer-" + uuid4().hex)
        self._alive()
        self._install_loader_catalog(writer_adapter, writer, mode)
        self._alive()
        return writer_adapter, writer
