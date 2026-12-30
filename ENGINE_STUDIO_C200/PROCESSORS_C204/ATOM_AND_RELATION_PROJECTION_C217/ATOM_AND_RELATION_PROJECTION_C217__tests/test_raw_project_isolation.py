"""Native raw startup and publication isolation under a shared resident loader."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import pytest

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._atomic_resident import (
    RawResidentProject,
    atomic_resident_projects,
)
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.project_discovery import (
    ProjectSelection,
)
from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    DatabaseOutcomeUnknown,
)

from .test_raw_publication_package import image as image
from .test_raw_publication_package import raw_startup as raw_startup


def _content(summary):
    header = {
        "atom_family": "SPEC",
        "atom_id": "AN-S-2",
        "tier": 2,
        "container": {"component": "C00"},
        "context": {"template": "decision", "viewpoint": "SWE"},
        "state": {"status": "active", "version": 1},
    }
    return (
        "---\n"
        + json.dumps(header)
        + "\n---\n## Summary\n"
        + summary
        + "\n## Decision\nKeep it\n## Details\nTest isolation\n"
    )


def _observe(resident, sql):
    return resident._raw.lane.writer.journal.read(uuid4().hex, sql)["data"][
        "rows"
    ]


def _wait_for(observe_state, expected):
    deadline = monotonic() + 8
    observed = None
    while monotonic() < deadline:
        if (observed := observe_state()) == expected:
            return
        sleep(0.03)
    pytest.fail(f"Expected {expected!r}; last observed {observed!r}")


def _staged(resident):
    return [
        value.splitlines()[1]
        for (value,) in _observe(
            resident,
            "SELECT content FROM anechoic_loader.stg_atoms WHERE valid_until IS NULL",
        )
    ]


def _published(resident):
    return _observe(
        resident, 'SELECT "Content.Summary" FROM atom_processor.mrt_atoms'
    )


def _project(root, label):
    project = root / label
    control = project / "control"
    control.mkdir(parents=True)
    declaration = (
        project / "AN-S-1-SWE-PROJECT_DECLARATION--declare-fixture.md"
    )
    declaration.write_text(label + " declaration")
    selection = ProjectSelection(
        project,
        control,
        declaration,
        label,
        "AN-",
        sha256(declaration.read_bytes()).hexdigest(),
    )
    carrier = control / "AN-S-2.md"
    carrier.write_text(_content(label + " first"))
    return selection, carrier


def test_nested_raw_projects_are_refused_before_creating_any_database(
    raw_startup, tmp_path
):
    root = tmp_path.resolve()
    parent, _ = _project(root, "parent")
    child, _ = _project(parent.control, "child")
    state = root / "state"
    state.mkdir(mode=0o700)
    with pytest.raises(ValueError, match="roots must not overlap"):
        raw_startup.prepare_projects(
            (parent, child), state, resident_staging=True
        )
    assert not list(state.iterdir())
    assert not (parent.root / ".anechoic_runtime").exists()
    assert not (child.root / ".anechoic_runtime").exists()


def test_raw_publication_unknown_pauses_only_one_project(raw_startup):
    with TemporaryDirectory(prefix="raw-two-", dir="/tmp") as scratch:
        root = Path(scratch).resolve()
        state = root / "state"
        state.mkdir(mode=0o700)
        a, alpha_file = _project(root, "alpha")
        b, beta_file = _project(root, "beta")
        owners, server = raw_startup.prepare_projects(
            (a, b), state, resident_staging=True
        )
        with (
            server,
            atomic_resident_projects(owners, state / "c211.sock") as (
                alpha,
                beta,
            ),
        ):
            assert isinstance(alpha, RawResidentProject) and isinstance(
                beta, RawResidentProject
            )
            assert alpha.staging.child is beta.staging.child
            assert alpha.staging.writer_id != beta.staging.writer_id
            assert (
                alpha.admission.database_path != beta.admission.database_path
            )
            alpha.start()
            beta.start()
            assert alpha.readiness is not None and beta.readiness is not None
            assert not beta._raw.lane.marker_confirmed(alpha.readiness)
            assert _published(alpha) == [["alpha first"]] and _published(
                beta
            ) == [["beta first"]]

            lost = alpha._raw.lane.writer.adapter
            write = lost.write_sql
            sent = []

            def drop_claim_reply(handle, invocation, transaction, **kwargs):
                sent.append(transaction)
                reply = write(handle, invocation, transaction, **kwargs)
                if transaction.endswith("/claim"):
                    raise DatabaseOutcomeUnknown(
                        "test lost the native claim receipt"
                    )
                return reply

            alpha_file.write_text(_content("alpha second"))
            beta_file.write_text(_content("beta second"))
            _wait_for(lambda: _staged(alpha), ["alpha second"])
            _wait_for(lambda: _staged(beta), ["beta second"])
            with patch.object(lost, "write_sql", side_effect=drop_claim_reply):
                assert alpha.advance_publication() is None
                assert alpha.advance_publication() is None
            assert (
                len(sent) == 2
                and sent[0].endswith("/reserve")
                and sent[1].endswith("/claim")
            )
            assert alpha.uncertain and alpha.readiness is None
            assert _observe(
                alpha,
                "SELECT settlement FROM atom_processor.ops_publication_commits ORDER BY generation_no",
            ) == [["committed"], ["dispatching"]]

            def advance_beta():
                beta.advance_publication()
                return _published(beta)

            _wait_for(advance_beta, [["beta second"]])
            assert beta.readiness is not None
            assert _published(alpha) == [["alpha first"]]
            alpha_file.write_text(_content("alpha third"))
            _wait_for(lambda: _staged(alpha), ["alpha third"])
            assert alpha.advance_publication() is None
            assert _staged(beta) == ["beta second"]
            assert _published(alpha) == [["alpha first"]]
