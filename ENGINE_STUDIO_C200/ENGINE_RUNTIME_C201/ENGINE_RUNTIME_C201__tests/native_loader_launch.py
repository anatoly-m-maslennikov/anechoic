"""Run one real resident C211 child against the disposable C202 fixture."""

import argparse
from pathlib import Path

from .._loader_launch import launch_loader
from .._loader_replies import start_loaders, stop_loaders
from .native_fixture import native_project


def check(binary):
    with native_project(binary) as (root, scope, c202, grants, adapter):
        writer_adapter = adapter(grants.writer)
        server_instance = writer_adapter._server_instance
        credential = writer_adapter._credential
        project = root / "project"
        folder = project / ".anechoic"
        folder.mkdir(parents=True)
        artifact = folder / "a.md"
        artifact.write_text(
            "---\nid: test\n---\n## Summary\nTest\n", encoding="utf-8"
        )
        project_input = {
            "folder": str(folder),
            "manifest": "fixture-manifest",
            "roots": [str(folder)],
            "project_declaration": None,
            "opening": vars(grants.writer),
            "statement": vars(grants.statement),
            "batch": vars(grants.batch),
            "credential": {
                "token": credential.token,
                "operations": list(credential.operations),
            },
        }
        roster = {
            "launch_id": "fixture-launch",
            "watcher_id": "shared-watcher",
            "c202_socket": str(c202),
            "server_instance": server_instance,
            "projects": [project_input],
        }
        binding = {
            "scope": {
                "project": scope.project,
                "runtime": scope.runtime,
                "instance_id": scope.instance_id,
            },
            "anechoic_folder": str(folder),
            "manifest": "fixture-manifest",
            "database": grants.writer.database,
            "storage_id": grants.writer.storage_id,
            "server_instance": server_instance,
            "watcher_id": "shared-watcher",
            "anechoic_roots": [str(folder)],
            "project_declaration": None,
        }
        address = root / "loader.sock"
        with launch_loader(address, roster) as launched:
            (writer_id,) = launched.writer_ids
            assert address.is_socket()
            start = start_loaders(
                address, binding, "start-1", "generation-1", writer_id
            )
            assert (
                start.registration is not None and start.stage is not None
            ), start.error
            reader = adapter(grants.reader)
            handle = reader.open_read("c201-launch-test-read")
            result = reader.read_sql(
                handle,
                "c201-launch-test-rows",
                "SELECT filepath FROM anechoic_loader.stg_atoms",
                context=grants.read,
            )
            assert result["data"]["rows"] == [[str(artifact)]]
            stop = stop_loaders(address, binding, "start-1", "stop-1")
            assert stop.removal is not None and stop.error is None, stop
        assert launched.process.returncode == 0
        assert not address.exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    check(parser.parse_args().binary.resolve(strict=True))
    print(
        "PASS C201 private pipe launch, one resident C211 socket, C202 staging and settled stop"
    )


if __name__ == "__main__":
    main()
