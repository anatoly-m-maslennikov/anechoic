"""Shared resident Loader launcher for native Studio diagnostics."""

from contextlib import contextmanager
from dataclasses import asdict

from ..._loader_launch import launch_loader


@contextmanager
def resident_loader(adapter, grants, folder, *, declaration=None, manifest):
    """Launch the existing C211 test binding without issuing new DB grants."""
    writer = adapter(grants.writer)
    credential = writer._credential
    server = writer._server_instance
    socket = credential.socket_path
    roots = [str(folder)]
    path = str(declaration) if declaration is not None else None
    selected = {
        "folder": str(folder),
        "manifest": manifest,
        "roots": roots,
        "project_declaration": path,
        "opening": asdict(grants.writer),
        "statement": asdict(grants.statement),
        "batch": asdict(grants.batch),
        "credential": {
            "token": credential.token,
            "operations": list(credential.operations),
        },
    }
    watcher = "fixture-watcher"
    roster = {
        "launch_id": "fixture-launch",
        "watcher_id": watcher,
        "c202_socket": str(socket),
        "server_instance": server,
        "projects": [selected],
    }
    binding = {
        "scope": {
            key: getattr(grants.writer, key)
            for key in ("project", "runtime", "instance_id")
        },
        "anechoic_folder": str(folder),
        "manifest": manifest,
        "database": grants.writer.database,
        "storage_id": grants.writer.storage_id,
        "server_instance": server,
        "watcher_id": watcher,
        "anechoic_roots": roots,
        "project_declaration": path,
    }
    address = socket.with_name("loader.sock")
    with launch_loader(address, roster) as child:
        yield child, binding
