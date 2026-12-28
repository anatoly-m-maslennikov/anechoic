"""Exercise the admission identity through real C209 -> native C202 opens."""

import argparse
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

import duckdb

from ...LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    C209Adapter,
    DatabaseCallError,
)
from ...SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.load_anechoic__shared import (
    Scope,
)
from .._c202_process import SharedC202
from .._live_admission import _AdapterCredential
from .._project_database_intake import admit_project_database
from ..startup_grants import _Issuer, _new_config


def seed(path, marker):
    with duckdb.connect(str(path)) as db:
        db.execute(
            "CREATE TABLE reopen_marker AS SELECT ? AS marker", [marker]
        )


class NativeExistingFileIdentity(TestCase):
    def __init__(self, binary):
        super().__init__()
        self.binary = binary

    @contextmanager
    def running(self, root, intake):
        config = _new_config()
        scope = Scope("existing-test", "native-test", str(uuid4()))
        issuer = _Issuer.for_existing(intake, scope, config)
        ro = issuer.owner("C201", "RO", (("read_sql", False),))
        rw = issuer.owner("C201", "RW", ())
        self.assertEqual(config["create_database"], [])
        grants = root / "grants.json"
        grants.touch(mode=0o600)
        grants.write_text(json.dumps(config), encoding="utf-8")
        socket = root / "db.sock"
        instance = config["server_instance"]
        credential = _AdapterCredential(
            socket,
            scope.instance_id,
            "C209",
            issuer.bearer,
            ("open_database", "execute_query"),
        )
        reader = C209Adapter(
            socket, ro.opening, credential=credential, server_instance=instance
        )
        writer = C209Adapter(
            socket, rw.opening, credential=credential, server_instance=instance
        )
        with SharedC202(self.binary, socket, grants, instance).running():
            yield reader, ro.statements[0], writer

    def check(self, *, replace):
        with TemporaryDirectory(prefix="db-id-", dir="/tmp") as scratch:
            root = Path(scratch).resolve()
            project = root / "project"
            state = project / ".anechoic_runtime"
            state.mkdir(parents=True)
            target = state / "project.duckdb"
            seed(target, "admitted")
            intake = admit_project_database(project)
            self.assertEqual(intake.branch, "existing")
            self.assertEqual(intake.target, target)
            admitted_bytes = target.read_bytes()
            parked = target.with_suffix(".selected")
            replacement_bytes = None
            with self.running(root, intake) as (reader, read_scope, writer):
                if replace:
                    target.rename(parked)
                    seed(target, "replacement")
                    replacement_bytes = target.read_bytes()
                    self.assertNotEqual(
                        admit_project_database(project).expected_file_identity,
                        intake.expected_file_identity,
                    )
                    for invoke in (reader.open_read, writer.open_write):
                        with self.assertRaises(DatabaseCallError) as refused:
                            invoke("first-open-replaced")
                        self.assertEqual(
                            refused.exception.code, "database_unavailable"
                        )
                        self.assertEqual(
                            refused.exception.invocation_id,
                            "first-open-replaced",
                        )
                else:
                    opened = reader.open_read("first-open-ro")
                    self.assertEqual(opened.invocation_id, "first-open-ro")
                    writable = writer.open_write("first-open-rw")
                    self.assertNotEqual(
                        opened.connection_id, writable.connection_id
                    )
                    reply = reader.read_sql(
                        opened,
                        "read-marker",
                        "SELECT marker FROM reopen_marker",
                        context=read_scope,
                    )
                    self.assertEqual(reply["data"]["rows"], [["admitted"]])
            if replace:
                self.assertEqual(parked.read_bytes(), admitted_bytes)
                self.assertEqual(target.read_bytes(), replacement_bytes)
                self.assertCountEqual(state.iterdir(), [target, parked])
            else:
                self.assertEqual(target.read_bytes(), admitted_bytes)
                self.assertEqual(list(state.iterdir()), [target])

    def runTest(self):
        self.check(replace=False)
        self.check(replace=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    NativeExistingFileIdentity(binary).debug()
    print(
        "PASS native open of the preselected file; replacement refused without mutation"
    )


if __name__ == "__main__":
    main()
