"""Check fresh C201 grant/schema acceptance on disposable C202, not Ready."""

import argparse
import json
import os
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    BatchAdmissionContext,
    C209Adapter,
)

from ...LIBRARIES.schema_setup.declarations import active_ddl, reflected
from ...LIBRARIES.schema_setup.schema_setup__shared import (
    OWNED_TABLES,
    OwnerCatalog,
    OwnerSetup,
    prepare_owned_schema,
    verify_retained_schema,
)
from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
)
from .. import _c202_process
from .._live_admission import _AdapterCredential
from ..startup_grants import issue_startup_grants
from .startup_release_cases import _STUDIO_ATOMS, _digest, generate


def _generated_case(root, artifact):
    plan = generate(root)
    expected = (
        json.dumps(plan, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    if artifact.read_bytes() != expected:
        raise ValueError(
            "Native startup case artifact is stale or not Active-Spec generated"
        )
    return plan["cases"][0]


def _catalog(atoms, owner, authorities):
    expected = {}
    for source in authorities:
        if source.get("owner") != owner:
            continue
        path = atoms / Path(source["path"]).relative_to(_STUDIO_ATOMS)
        if not path.is_file() or _digest(path) != source["sha256"]:
            raise ValueError(
                f"Native DDL input does not match Active {source['pin']} for {owner}: {path}"
            )
        expected[source["table"]] = source["pin"]
    rows = active_ddl(atoms, owner, OWNED_TABLES[owner])
    if (
        len(rows) != len(expected)
        or {row.name: row.atom_revision for row in rows} != expected
    ):
        raise ValueError(
            f"Native DDL roster does not match Active pins for {owner}"
        )
    catalog = OwnerCatalog(owner, rows)
    catalog = reflected(catalog)
    catalog.verify(catalog.basis)
    return catalog


def _schema_grants(issued, owners):
    result = []
    for owner, spec in zip(
        owners,
        (issued.loader, issued.projection_write, issued.model),
        strict=True,
    ):
        grant = spec.statements[0]
        if (
            spec.opening.original_component != owner
            or not isinstance(grant, BatchAdmissionContext)
            or grant.original_component != owner
            or grant.operation != "prepare_schema"
        ):
            raise ValueError(
                f"C201 did not issue separate owner schema authority for {owner}"
            )
        result.append((owner, spec.opening, grant))
    return result


def _install_schema(adapter, owner, grant, catalog):
    writer = adapter.open_write(owner + "-grant-smoke")
    receipt = prepare_owned_schema(
        OwnerSetup(adapter, writer, grant, catalog, catalog.basis), owner
    )
    if (
        receipt.owner != owner
        or receipt.writer != writer
        or receipt.basis != catalog.basis
        or receipt.tables != catalog.tables
        or receipt.views
        or receipt.transaction_id != f"{owner}/schema"
        or not receipt.commit_id
    ):
        raise ValueError(
            f"Native schema settlement disagrees with {owner} grant/catalog"
        )


def check(binary, atoms, artifact):
    case = _generated_case(Path.cwd().resolve(), artifact)
    owners = case["owner_roster"]
    catalogs = {
        owner: _catalog(atoms, owner, case["authorities"]) for owner in owners
    }
    with TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp).resolve()
        private = root / ".anechoic_runtime"
        private.mkdir(mode=0o700)
        database, socket = private / "project.duckdb", private / "db.sock"
        scope = Scope("studio-grants", "c201", str(uuid4()))
        issued = issue_startup_grants(private, database, scope)
        schema_grants = _schema_grants(issued, owners)
        if (
            issued.create.original_component != "C201"
            or issued.create.operation != "provision_database"
            or issued.projection_read.opening.original_component != "C217"
        ):
            raise ValueError(
                "Native case requires the issued C201 provision and C217 read grants"
            )
        credential = _AdapterCredential(
            socket_path=socket,
            instance_id=scope.instance_id,
            component="C209",
            token=issued.adapter_bearer,
            operations=(
                "create_database",
                "open_database",
                "execute_query",
                "execute_query_batch",
            ),
        )

        def adapter_for(context):
            return C209Adapter(
                socket,
                context,
                credential=credential,
                server_instance=issued.server_instance,
            )

        process = _c202_process.launch(
            binary, socket, issued.file, os.environ, issued.runtime_token
        )
        try:
            _c202_process.await_health(
                process, socket, issued.server_instance, issued.runtime_token
            )
            adapter_for(issued.create).provision_database("grant-smoke-create")
            if not database.is_file():
                raise ValueError(
                    "Native provision did not create the selected database"
                )
            for owner, opening, grant in schema_grants:
                _install_schema(
                    adapter_for(opening), owner, grant, catalogs[owner]
                )
            reader = adapter_for(issued.projection_read.opening)
            handle = reader.open_read("grant-smoke-read")
            query = partial(
                reader.read_sql,
                handle,
                context=issued.projection_read.statements[0],
            )
            catalog = catalogs["C217"]
            verify_retained_schema(
                catalog, catalog.basis, query, "grant-smoke-schema"
            )
            result = query(
                "grant-smoke-query",
                "SELECT (SELECT count(*) FROM atom_processor.int_parsed_atoms), "
                "(SELECT count(*) FROM atom_processor.ops_startup_reprojection)",
            )
            if result["data"]["rows"] != [[0, 0]]:
                raise ValueError(
                    "Native C217 fresh fixed tables are not empty"
                )
        finally:
            _c202_process.stop(process)
    print(
        "PASS native C202 accepted C201-issued fresh provision, fixed schema commits "
        "for C211/C217/C213, and C217 RO (grant/schema acceptance only; not Ready)"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("atoms", type=Path)
    parser.add_argument("generated_cases", type=Path)
    args = parser.parse_args()
    check(
        args.binary.resolve(strict=True),
        args.atoms.resolve(strict=True),
        args.generated_cases.resolve(strict=True),
    )
