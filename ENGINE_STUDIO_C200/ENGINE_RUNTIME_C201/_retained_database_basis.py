"""Read-only C201 preflight for an admitted existing Project DB."""

from functools import partial

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ..LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import AdmissionContext
from ..LIBRARIES.schema_setup.schema_setup__shared import (
    OwnerCatalog,
    verify_retained_schema,
)
from ..PROCESSORS_C204.PROJECT_MODEL_C213.model_build__shared import (
    verify_retained_model,
)
from .startup_grants import OwnerGrants


@dataclass(
    frozen=True, slots=True, config=ConfigDict(strict=True, extra="forbid")
)
class RetainedOwner:
    catalog: InstanceOf[OwnerCatalog]
    expected_basis: str
    reader: InstanceOf[OwnerGrants]


def verify_retained_basis(
    adapter_for,
    invocation: str,
    verified,
    *,
    loader: RetainedOwner,
    projection: RetainedOwner,
    model: RetainedOwner,
    structure: RetainedOwner | None = None,
):
    """Check fixed installed catalogs and the already verified startup Model.

    The caller supplies grants and an adapter factory already bound to the existing
    branch's selected path and C202 instance. This is not a path/identity check or a
    check of C217's publication-derived objects. Return the bound C217 reader for
    that layout check. Success does not authorize Ready.
    """
    owners = [("C211", loader), ("C217", projection)]
    if structure is not None:
        owners.append(("C214", structure))
    owners.append(("C213", model))
    bindings = []
    for owner, installed in owners:
        grants = installed.reader
        if (
            installed.catalog.owner != owner
            or type(grants.opening) is not AdmissionContext
            or grants.opening.original_component != owner
            or grants.opening.operation != "open_read"
            or len(grants.statements) != 1
        ):
            raise ValueError(
                f"Retained schema requires the issued {owner} RO owner binding"
            )
        (read,) = grants.statements
        if (
            type(read) is not AdmissionContext
            or read.original_component != owner
            or read.operation != "read_sql"
        ):
            raise ValueError(
                f"Retained schema requires the issued {owner} read_sql grant"
            )
        bindings.append((installed, grants.opening, read))
    contexts = [
        grant for _, opening, read in bindings for grant in (opening, read)
    ]
    if len(
        {
            (
                g.project,
                g.runtime,
                g.instance_id,
                g.database,
                g.storage_id,
                g.target,
            )
            for g in contexts
        }
    ) != 1 or len({g.authority_ref for g in contexts}) != len(contexts):
        raise ValueError(
            "Retained verification requires separate read grants on one Project DB"
        )

    readers = {}
    for installed, opening, read in bindings:
        exchange = f"{invocation}/{installed.catalog.owner}"
        adapter = adapter_for(opening)
        handle = adapter.open_read(f"{exchange}/open")
        query = partial(adapter.read_sql, handle, context=read)
        readers[installed.catalog.owner] = query
        verify_retained_schema(
            installed.catalog, installed.expected_basis, query, exchange
        )
        if installed is model:
            verify_retained_model(
                query, f"{exchange}/basis", verified.basis, verified.document
            )
    return readers["C217"]
