"""Check C217 retained layout through a disposable, read-only native C202."""

import argparse
import json
from functools import partial
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

import duckdb

from ....ENGINE_RUNTIME_C201._c202_process import SharedC202
from ....LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import C209Adapter
from ....LIBRARIES.schema_setup.declarations import owner_catalog
from ....SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    Scope,
)
from .._compiler import ImageBasis, lower_projection_layout
from ..publish_atoms_and_relations__shared import (
    verify_retained_projection_layout,
)
from .native_projection_fixture import SPEC, _Credential, contexts


def seed(database, catalog, ddl, case):
    with duckdb.connect(str(database)) as connection:
        for sql, parameters in catalog.statements():
            connection.execute(sql, parameters)
        if case == "missing_table":
            return
        table = ddl["definition"]
        if case == "wrong_table":
            table = table.replace(
                "    PRIMARY KEY", "    extra INTEGER,\n    PRIMARY KEY"
            )
        connection.execute(table)
        if case == "missing_view":
            return
        view = ddl["view"]
        if case == "wrong_view":
            view = view.rstrip().removesuffix(";") + " AND false;"
        connection.execute(view)


def check(binary, image, catalog, ddl, case, failure):
    with TemporaryDirectory(prefix="c217-retained-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        state = root / "project" / ".anechoic_runtime"
        state.mkdir(parents=True)
        database = state / "project.duckdb"
        seed(database, catalog, ddl, case)
        original = database.read_bytes()

        scope = Scope("projection-test", "retained-test", str(uuid4()))
        bearer, instance = token_urlsafe(32), str(uuid4())
        grants = contexts(scope)
        opening, read = grants.projection_ro, grants.projection_read
        common = {"mode": "RO", "caller": "C209", "bearer": bearer}
        config = {
            "server_instance": instance,
            "create_database": [],
            "open_database": [
                {**vars(opening), **common, "path": str(database)}
            ],
            "execute_query": [
                {
                    **vars(read),
                    **common,
                    "open_authority_ref": opening.authority_ref,
                }
            ],
        }
        path, socket = root / "grants.json", root / "serve.sock"
        path.touch(mode=0o600)
        path.write_text(json.dumps(config), encoding="utf-8")
        credential = _Credential(
            socket,
            scope.instance_id,
            "C209",
            bearer,
            ("open_database", "execute_query"),
        )
        with SharedC202(binary, socket, path, instance).running():
            adapter = C209Adapter(
                socket,
                opening,
                credential=credential,
                server_instance=instance,
            )
            reader = adapter.open_read("retained/open")
            verify = partial(
                verify_retained_projection_layout,
                partial(adapter.read_sql, reader, context=read),
                "retained",
                image,
                catalog,
                catalog.basis,
                project_config=True,
            )
            if failure:
                with TestCase().assertRaisesRegex(ValueError, failure):
                    verify()
            else:
                assert verify().definition == ddl["definition"]
        assert database.read_bytes() == original
        assert list(state.iterdir()) == [database]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "binary",
        "model",
        "package",
        "lean",
        "formal_package",
        "rule_package",
    ):
        parser.add_argument(
            name, type=lambda value: Path(value).resolve(strict=True)
        )
    args = vars(parser.parse_args())
    binary = args.pop("binary")
    image = ImageBasis(**args)
    catalog = owner_catalog(SPEC.parent, "C217")
    ddl = lower_projection_layout(image, project_config=True)
    for case, failure in (
        ("exact", None),
        (
            "missing_table",
            r"Missing retained C217 output: atom_processor\.mrt_atoms$",
        ),
        (
            "missing_view",
            r"Missing retained C217 output: atom_processor\.mrt_current_hashes$",
        ),
        (
            "wrong_table",
            r"Retained C217 layout differs: atom_processor\.mrt_atoms$",
        ),
        (
            "wrong_view",
            r"Retained C217 layout differs: atom_processor\.mrt_current_hashes$",
        ),
    ):
        check(binary, image, catalog, ddl, case, failure)
        print(f"PASS retained layout: {case}", flush=True)


if __name__ == "__main__":
    main()
