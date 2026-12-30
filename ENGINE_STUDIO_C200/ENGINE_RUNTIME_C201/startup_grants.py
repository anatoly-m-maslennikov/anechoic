"""Plan the fixed C202 authorities for C201 Project startup."""

import json
import os
from dataclasses import field
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
)

from ..SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
)
from ._project_database_intake import ProjectDatabaseIntake
from ._staging_binding import canonical_directory, identifier


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class OwnerGrants:
    opening: AdmissionContext
    statements: tuple[AdmissionContext, ...]


@dataclass(
    frozen=True,
    config=ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True),
)
class StartupGrants:
    file: Path
    server_instance: str
    runtime_token: str = field(repr=False)
    adapter_bearer: str = field(repr=False)
    create: AdmissionContext
    loader: OwnerGrants
    model: OwnerGrants
    projection_write: OwnerGrants
    projection_read: OwnerGrants
    lifecycle: tuple[OwnerGrants, OwnerGrants, OwnerGrants] | None = None
    query: OwnerGrants | None = None


@dataclass(frozen=True)
class _FreshProjectBinding:
    database: Path
    scope: Scope
    lifecycle: bool = False
    raw_staging: bool = False


@dataclass(frozen=True)
class _RetainedProjectBinding:
    intake: ProjectDatabaseIntake
    scope: Scope
    lifecycle: bool = False


@dataclass(frozen=True)
class _RetainedResidentGrants:
    loader_write: OwnerGrants
    projection_write: OwnerGrants
    query: OwnerGrants


@dataclass(frozen=True)
class _RetainedProjectGrants:
    adapter_bearer: str = field(repr=False)
    loader: OwnerGrants
    projection: OwnerGrants
    model: OwnerGrants
    resident: _RetainedResidentGrants | None

    @property
    def storage_id(self) -> str:
        return self.loader.opening.storage_id


@dataclass(frozen=True)
class _ProjectGrants:
    adapter_bearer: str = field(repr=False)
    create: AdmissionContext
    loader: OwnerGrants
    model: OwnerGrants
    projection_write: OwnerGrants
    projection_read: OwnerGrants
    lifecycle: tuple[OwnerGrants, OwnerGrants, OwnerGrants] | None
    query: OwnerGrants | None
    checkpoint_read: OwnerGrants | None = None

    @property
    def storage_id(self) -> str:
        return self.create.storage_id


def _new_config():
    return {
        "server_instance": str(uuid4()),
        "create_database": [],
        "open_database": [],
        "execute_query": [],
    }


def _plan_shared_startup_grants(
    bindings: tuple[_FreshProjectBinding | _RetainedProjectBinding, ...],
    *,
    resident_staging: bool = False,
) -> tuple[dict, tuple[_ProjectGrants | _RetainedProjectGrants, ...]]:
    """Build one config for Projects with already-selected branches.

    Prefix each Project\'s grants because C202 indexes by reference alone.
    """
    config = _new_config()
    grants = []
    for index, binding in enumerate(bindings):
        prefix = f"{index}/"
        if isinstance(binding, _RetainedProjectBinding):
            issuer = _Issuer.for_existing(
                binding.intake, binding.scope, config, ref_prefix=prefix
            )
            grants.append(
                issuer.plan_retained(
                    resident_staging=resident_staging,
                    lifecycle=binding.lifecycle,
                )
            )
        else:
            issuer = _Issuer(
                binding.database, binding.scope, config, ref_prefix=prefix
            )
            grants.append(
                issuer.plan(
                    lifecycle=binding.lifecycle,
                    resident_staging=resident_staging,
                    raw_staging=binding.raw_staging,
                )
            )
    return config, tuple(grants)


def issue_startup_grants(
    private: Path, database: Path, scope: Scope, *, lifecycle=False
) -> StartupGrants:
    """Bind new credentials and scoped operations to one absolute database path."""
    if (
        not canonical_directory(private)
        or private.stat().st_uid != os.getuid()
        or private.stat().st_mode & 0o077
        or not canonical_directory(database.parent)
        or database.exists()
        or database.is_symlink()
        or not database.name
        or type(scope) is not Scope
        or not all(identifier(value) for value in vars(scope).values())
    ):
        raise ValueError(
            "Grant issuance requires a private runtime directory and a fresh Project DB"
        )
    config = _new_config()
    grants = _Issuer(database, scope, config).plan(lifecycle=lifecycle)
    path = private / "c202-grants.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(config, stream)
    return StartupGrants(
        path,
        config["server_instance"],
        token_urlsafe(32),
        grants.adapter_bearer,
        grants.create,
        grants.loader,
        grants.model,
        grants.projection_write,
        grants.projection_read,
        grants.lifecycle,
        grants.query,
    )


class _Issuer:
    def __init__(self, database, scope, config, *, ref_prefix=""):
        self.database = database
        self.scope = scope
        self.config = config
        self.ref_prefix = ref_prefix
        self.bearer = token_urlsafe(32)
        self.storage = str(uuid4())
        self._expected_file_identity: dict[str, int] | None = None

    @classmethod
    def for_existing(
        cls, intake: ProjectDatabaseIntake, scope, config, *, ref_prefix=""
    ):
        """Issue open/execute grants for the retained file, not for provisioning."""
        expected = intake.expected_file_identity
        if expected is None:
            raise ValueError("Expected a retained Project database identity")
        issuer = cls(intake.target, scope, config, ref_prefix=ref_prefix)
        issuer._expected_file_identity = {
            "device": expected.device,
            "inode": expected.inode,
        }
        return issuer

    def context(self, component, operation, *, batch=False):
        kind = BatchAdmissionContext if batch else AdmissionContext
        ref = f"{component}/{operation}/{'batch' if batch else 'single'}"
        return kind(
            self.scope.project,
            self.scope.runtime,
            self.scope.instance_id,
            "project",
            self.storage,
            "project-db",
            operation,
            self.ref_prefix + ref,
            original_component=component,
        )

    def row(self, context):
        return {**vars(context), "caller": "C209", "bearer": self.bearer}

    def owner(self, component, mode, operations):
        opening = self.context(
            component, "open_write" if mode == "RW" else "open_read"
        )
        row = {**self.row(opening), "mode": mode, "path": str(self.database)}
        if self._expected_file_identity is not None:
            row["expected_file_identity"] = dict(self._expected_file_identity)
        self.config["open_database"].append(row)
        statements = tuple(
            self.context(component, operation, batch=batch)
            for operation, batch in operations
        )
        self.config["execute_query"].extend(
            {
                **self.row(ctx),
                "mode": mode,
                "open_authority_ref": opening.authority_ref,
                **(
                    {"internal_batch": True}
                    if type(ctx) is BatchAdmissionContext
                    else {}
                ),
            }
            for ctx in statements
        )
        return OwnerGrants(opening, statements)

    def _tool_grants(self, *, fresh):
        structure_write = (
            (("prepare_schema", True), ("compileStructure", True))
            if fresh
            else (("compileStructure", True),)
        )
        tools = (
            self.owner("C214", "RW", structure_write),
            self.owner("C214", "RO", (("read_sql", False),)),
            self.owner("C218", "RO", (("read_sql", False),)),
        )
        return tools, self.owner("C221", "RO", (("read_sql", False),))

    def plan_retained(
        self, *, resident_staging: bool, lifecycle: bool = False
    ) -> _RetainedProjectGrants:
        if self._expected_file_identity is None:
            raise ValueError(
                "Retained preflight requires an identity-pinned database"
            )
        resident = None
        if resident_staging:
            query = self.owner("C221", "RO", (("read_sql", False),))
            resident = _RetainedResidentGrants(
                self.owner(
                    "C211",
                    "RW",
                    (("load_anechoic", False), ("load_anechoic", True)),
                ),
                self.owner(
                    "C217", "RW", (("publish_atoms_and_relations", True),)
                ),
                query,
            )
        return _RetainedProjectGrants(
            self.bearer,
            self.owner("C211", "RO", (("read_sql", False),)),
            self.owner("C217", "RO", (("read_sql", False),)),
            self.owner("C213", "RO", (("read_sql", False),)),
            resident,
        )

    def plan(
        self, *, lifecycle, resident_staging=False, raw_staging=False
    ) -> _ProjectGrants:
        if raw_staging and not resident_staging:
            raise ValueError("Raw staging requires resident admission")
        if self._expected_file_identity is not None:
            raise ValueError("Cannot provision an existing Project database")
        create = self.context("C201", "provision_database")
        self.config["create_database"].append(
            {**self.row(create), "path": str(self.database)}
        )
        loader = self.owner(
            "C211",
            "RW",
            (
                ("prepare_schema", True),
                ("load_anechoic", False),
                ("load_anechoic", True),
            ),
        )
        model = self.owner(
            "C213", "RW", (("prepare_schema", True), ("bootstrap_model", True))
        )
        projection_write = self.owner(
            "C217",
            "RW",
            (("prepare_schema", True), ("publish_atoms_and_relations", True)),
        )
        projection_read = self.owner("C217", "RO", (("read_sql", False),))
        if resident_staging:
            tools = None
            query = self.owner("C221", "RO", (("read_sql", False),))
        elif lifecycle:
            tools, query = self._tool_grants(fresh=True)
        else:
            tools, query = None, None
        return _ProjectGrants(
            self.bearer,
            create,
            loader,
            model,
            projection_write,
            projection_read,
            tools,
            query,
            self.owner("C211", "RO", (("read_sql", False),))
            if raw_staging
            else None,
        )
