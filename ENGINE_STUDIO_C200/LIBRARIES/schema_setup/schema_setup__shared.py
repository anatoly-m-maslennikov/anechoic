"""Apply a verified image catalog under the schema object's issued owner grant."""

import json
import re
from hashlib import sha256

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)

_STARTUP_REPROJECTION = "atom_processor.ops_startup_reprojection"

OWNED_TABLES = {
    "C211": frozenset(
        (
            "anechoic_loader.stg_atoms",
            "anechoic_loader.stg_ops_ingestion_issues_atoms",
            "anechoic_loader.stg_ops_load_attempts",
        )
    ),
    "C217": frozenset(
        (
            "atom_processor.int_parsed_atoms",
            "atom_processor.int_parsed_atom_relations",
            "atom_processor.ops_parse_atom_issues",
            _STARTUP_REPROJECTION,
        )
    ),
    "C213": frozenset(("canon.mrt_model", "canon.mrt_resolved_templates")),
}
RAW_PUBLICATION_TABLES = {
    "C211": OWNED_TABLES["C211"] | {"anechoic_loader.stg_watch_checkpoint"},
    "C217": (OWNED_TABLES["C217"] - {_STARTUP_REPROJECTION})
    | {"atom_processor.ops_publication_commits"},
}
CANON_OUTPUTS = {
    "C213": OWNED_TABLES["C213"],
    "C214": frozenset(
        ("canon.mrt_project", "canon.mrt_components", "canon.mrt_endpoints")
    ),
    "C215": frozenset(("canon.mrt_formal_spec",)),
}
CANON_LABELS = {"C213": "model", "C214": "structure", "C215": "formal_spec"}
CANON_TABLES = {
    owner: outputs
    | {
        f"canon.ops_{CANON_LABELS[owner]}_{kind}"
        for kind in ("applied", "attempts", "compile_issues")
    }
    for owner, outputs in CANON_OUTPUTS.items()
}
CANON_VIEWS = {
    "C213": frozenset(
        {
            "canon.v_resolved_template_identities",
            "canon.v_resolved_template_sections",
            "canon.v_resolved_relation_catalog",
        }
    ),
    "C214": frozenset(
        {"canon.v_component_ancestry", "canon.v_structure_source_owners"}
    ),
    "C215": frozenset({"canon.v_checked_endpoint_spec"}),
}
CREATE = re.compile(r"^CREATE TABLE IF NOT EXISTS ([a-z_]+\.[a-z_]+)\s*\(")
_CREATE_PLAIN_TABLE = re.compile(r"^CREATE TABLE ([a-z_]+\.[a-z_]+)\s*\(")
CREATE_VIEW = re.compile(
    r"^CREATE VIEW IF NOT EXISTS ([a-z_]+\.[a-z_]+)\s+AS\b"
)
_EXACT_REFLECTION = "count(*) = 1 AND coalesce(bool_and(sql = ?),false)"
_TABLE_REFLECTION = (
    "FROM duckdb_tables() WHERE database_name = current_database() "
    "AND schema_name || '.' || table_name = ?"
)
_VIEW_REFLECTION = (
    "FROM duckdb_views() WHERE database_name = current_database() "
    "AND schema_name || '.' || view_name = ?"
)
VERIFY = (
    f"SELECT CASE WHEN {_EXACT_REFLECTION} THEN true "
    f"ELSE error('Owner table definition differs') END {_TABLE_REFLECTION};"
)
VERIFY_VIEW = (
    f"SELECT CASE WHEN {_EXACT_REFLECTION} THEN true "
    f"ELSE error('Owner view definition differs') END {_VIEW_REFLECTION};"
)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class Declaration:
    atom_revision: str
    owner: str
    name: str
    sql: str
    reflection: str


def _targets_declared_object(row: Declaration, *, view: bool = False) -> bool:
    """Recognize the exact fixed owner object, including C217 fresh-only DDL."""
    if not view and row.name == _STARTUP_REPROJECTION:
        if (row.owner, row.atom_revision) != ("C217", "AN-S-5931@1"):
            return False
        create = _CREATE_PLAIN_TABLE
    elif not view and row.name == "atom_processor.ops_publication_commits":
        if (row.owner, row.atom_revision) != ("C217", "AN-S-5931@2"):
            return False
        create = _CREATE_PLAIN_TABLE
    else:
        create = CREATE_VIEW if view else CREATE
    target = create.match(row.sql)
    return target is not None and target[1] == row.name


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class OwnerCatalog:
    owner: str
    declarations: tuple[Declaration, ...]
    regular_canon: bool = False
    view_declarations: tuple[Declaration, ...] = ()
    include_views: bool = False
    raw_publication: bool = False

    @property
    def views(self):
        return tuple(row.name for row in self.view_declarations)

    @property
    def tables(self):
        return tuple(row.name for row in self.declarations)

    @property
    def basis(self):
        payload = [self.owner, [vars(row) for row in self.declarations]]
        if self.include_views:
            payload.append([vars(row) for row in self.view_declarations])
        return sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()

    def _verify_rows(self, rows, required, *, view=False):
        names = {row.name for row in rows}
        if names != required or len(names) != len(rows):
            raise ValueError(
                "Missing, duplicate, or foreign owner catalog objects"
            )
        for row in rows:
            if (
                row.owner != self.owner
                or not row.atom_revision
                or not row.reflection
                or not _targets_declared_object(row, view=view)
            ):
                raise ValueError(
                    "DDL declaration does not match the owner and object"
                )

    def verify(self, expected_basis):
        if self.basis != expected_basis:
            raise ValueError("Unpinned owner catalog")
        if self.raw_publication:
            if self.regular_canon or self.owner not in RAW_PUBLICATION_TABLES:
                raise ValueError(
                    "Unexpected raw publication owner catalog mode"
                )
            required = RAW_PUBLICATION_TABLES[self.owner]
        else:
            required = (
                CANON_TABLES if self.regular_canon else OWNED_TABLES
            ).get(self.owner)
        self._verify_rows(self.declarations, required)
        if self.include_views and (
            not self.regular_canon or self.owner not in CANON_VIEWS
        ):
            raise ValueError(
                "Owner has no registered views for this catalog mode"
            )
        self._verify_rows(
            self.view_declarations,
            CANON_VIEWS[self.owner] if self.include_views else frozenset(),
            view=True,
        )

    def statements(self):
        schemas = sorted({name.split(".", 1)[0] for name in self.tables})
        return (
            [
                (f"CREATE SCHEMA IF NOT EXISTS {schema};", [])
                for schema in schemas
            ]
            + [
                (row.sql, [])
                for row in (*self.declarations, *self.view_declarations)
            ]
            + [
                (VERIFY, [row.reflection, row.name])
                for row in self.declarations
            ]
            + [
                (VERIFY_VIEW, [row.reflection, row.name])
                for row in self.view_declarations
            ]
        )


def verify_retained_schema(
    catalog: OwnerCatalog, expected_basis: str, read, invocation: str
):
    """Compare installed definitions via a bound owner read; never run catalog DDL."""
    catalog.verify(expected_basis)
    for declarations, source in (
        (catalog.declarations, _TABLE_REFLECTION),
        (catalog.view_declarations, _VIEW_REFLECTION),
    ):
        for row in declarations:
            reply = read(
                f"{invocation}/{row.name}",
                f"SELECT {_EXACT_REFLECTION} {source};",
                [row.reflection, row.name],
            )
            rows = reply["data"]["rows"]
            if len(rows) != 1 or len(rows[0]) != 1 or rows[0][0] is not True:
                raise ValueError(
                    f"Retained {catalog.owner} schema differs: {row.name}"
                )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class OwnerSetup:
    adapter: InstanceOf[C209Adapter]
    writer: InstanceOf[Connection]
    grant: InstanceOf[BatchAdmissionContext]
    catalog: OwnerCatalog
    expected_basis: str

    def verify(self):
        self.catalog.verify(self.expected_basis)
        self.adapter._check_handle(self.writer, "RW")
        self.adapter._execute_batch_context(self.grant)
        if (
            type(self.grant) is not BatchAdmissionContext
            or self.grant.operation != "prepare_schema"
            or self.grant.original_component != self.catalog.owner
            or self.writer.original_component != self.catalog.owner
        ):
            raise ValueError(
                "Schema setup requires the DDL owner's separate issued batch grant"
            )


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class OwnerSetupReceipt:
    owner: str
    basis: str
    tables: tuple[str, ...]
    writer: InstanceOf[Connection]
    transaction_id: str
    commit_id: str
    views: tuple[str, ...] = ()


def prepare_owned_schema(
    setup: OwnerSetup, invocation: str
) -> OwnerSetupReceipt:
    """Apply one owner catalog atomically; C209's unknown write is propagated."""
    setup.verify()
    transaction = f"{invocation}/schema"
    reply = setup.adapter.write_sql(
        setup.writer,
        transaction,
        transaction,
        statements=setup.catalog.statements(),
        batch_context=setup.grant,
    )
    outcome = reply["outcome"]
    return OwnerSetupReceipt(
        setup.catalog.owner,
        setup.expected_basis,
        setup.catalog.tables,
        setup.writer,
        outcome["transaction_id"],
        outcome["commit_id"],
        setup.catalog.views,
    )
