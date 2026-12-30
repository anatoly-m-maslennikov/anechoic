"""Foreground entrypoint for a local-only Studio container."""

import argparse
import json
import logging
import os
import signal
from functools import partial
from pathlib import Path
from threading import Event

from ..LIBRARIES.schema_setup.declarations import (
    has_active_raw_publication,
    owner_catalog,
    raw_publication_catalog,
)
from ..PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
)
from ._atomic_resident import atomic_resident_projects
from ._staging_binding import canonical_directory
from .packaged_admission import InstalledStartup
from .project_runtime_supervision import supervise_enabled_projects
from .service_children import start_services
from .startup_diagnostics import LOGGER as startup_logger


def installed(root: Path) -> InstalledStartup:
    atoms = root / "atoms"
    selected_catalog = (
        raw_publication_catalog
        if has_active_raw_publication(atoms)
        else owner_catalog
    )
    catalogs = [selected_catalog(atoms, owner) for owner in ("C211", "C217")]
    catalogs.append(owner_catalog(atoms, "C213"))
    image = ImageBasis(
        root / "model.json",
        root / "model-package",
        root / "lean/bin/lean",
        root / "formal-package",
        root / "rule-package",
    )
    return InstalledStartup(root / "bin/anechoic-db-kernel", image, *catalogs)


def write_session(path, project_folders, port):
    records = [{"project_folder": folder} for folder in project_folders]
    pending = path.with_suffix(".pending")
    fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"port": port, "projects": records}, stream)
        os.link(pending, path)
    finally:
        pending.unlink()


def run(settings, state, package, host):
    if (
        not canonical_directory(state)
        or state.stat().st_uid != os.getuid()
        or state.stat().st_mode & 0o077
        or any(state.iterdir())
    ):
        raise ValueError(
            "Use an empty, private, Runtime-owned state directory for this launch"
        )
    startup = installed(package)
    stopping = Event()

    def request_stop(_signum, _frame):
        stopping.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    with supervise_enabled_projects(
        settings,
        prepare_projects=partial(
            startup.prepare_projects, run_dir=state, resident_staging=True
        ),
        launch_residents=partial(
            atomic_resident_projects,
            address=state / "c211.sock",
            shutdown=stopping,
        ),
        launch_services=start_services,
        mcp_host=host,
        require_mcp_folders=True,
    ) as (owners, _bindings, children, database):
        if not owners or children is None or database is None:
            raise ValueError(
                "Packaged Studio requires at least one enabled Project"
            )
        session = state / "session.json"
        write_session(session, children[1].project_folders, children[1].port)
        try:
            while not stopping.wait(0.25):
                database.require_ready()
                if any(child.process.poll() is not None for child in children):
                    raise RuntimeError(
                        "A Studio service exited; startup does not restart it"
                    )
                owners[0].staging.require_alive()
                for owner in owners:
                    owner.advance_publication()
        finally:
            session.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument(
        "--state", type=Path, default=Path("/var/lib/anechoic")
    )
    parser.add_argument("--package", type=Path, default=Path("/opt/anechoic"))
    parser.add_argument(
        "--listen",
        default="127.0.0.1",
        help="Explicit C207 listen address inside the container",
    )
    args = parser.parse_args()
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            "%(timestamp)s %(component)s %(levelname)s %(operation)s %(outcome)s id=%(correlation_id)s",
        )
    )
    startup_logger.addHandler(handler)
    startup_logger.setLevel(logging.INFO)
    startup_logger.propagate = False
    run(args.settings, args.state, args.package, args.listen)


if __name__ == "__main__":
    main()
