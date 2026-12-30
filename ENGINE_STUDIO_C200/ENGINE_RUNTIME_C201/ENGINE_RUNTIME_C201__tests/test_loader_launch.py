"""Check the one C211 launch receipt before any loader request can run."""

from copy import deepcopy

import pytest

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201._loader_launch import (
    LoaderStartupError,
    verify_startup_receipt,
)


@pytest.fixture
def startup():
    opening = {
        "project": "A",
        "runtime": "runtime",
        "instance_id": "instance",
        "database": "/a/.anechoic_runtime/project.duckdb",
        "storage_id": "storage-a",
        "original_component": "C211",
    }
    peer_opening = {
        **opening,
        "project": "B",
        "instance_id": "peer",
        "storage_id": "storage-b",
        "database": "/b/.anechoic_runtime/project.duckdb",
    }
    prefix = {
        "launch_id": "launch",
        "watcher_id": "watcher",
        "server_instance": "c202",
    }
    roster = {
        **prefix,
        "projects": [{"opening": opening}, {"opening": peer_opening}],
    }
    receipt = {
        **prefix,
        "writers": [
            {
                **opening,
                "mode": "RW",
                "invocation_id": "launch/writer/0",
                "connection_id": "writer-a",
            },
            {
                **peer_opening,
                "mode": "RW",
                "invocation_id": "launch/writer/1",
                "connection_id": "writer-b",
            },
        ],
    }
    return roster, receipt


def test_accepts_one_exact_roster_in_admitted_order(startup):
    assert verify_startup_receipt(*startup) == ("writer-a", "writer-b")


@pytest.mark.parametrize(
    "field", ("launch_id", "server_instance", "watcher_id")
)
def test_refuses_wrong_process_identity(startup, field):
    roster, receipt = startup
    with pytest.raises(LoaderStartupError, match="admitted launch"):
        verify_startup_receipt(roster, {**receipt, field: "wrong"})


def test_raw_project_requires_its_own_correlated_read_receipt(startup):
    roster, receipt = startup
    opening = roster["projects"][1]["opening"]
    roster["projects"][1]["checkpoint"] = {"opening": opening}
    reader = {
        **opening,
        "mode": "RO",
        "invocation_id": "launch/checkpoint/1",
        "connection_id": "reader-b",
    }
    with pytest.raises(LoaderStartupError, match="Malformed"):
        verify_startup_receipt(roster, receipt)
    assert verify_startup_receipt(
        roster, {**receipt, "checkpoint_readers": [reader]}
    ) == ("writer-a", "writer-b")
    for field in ("mode", "project", "storage_id", "invocation_id"):
        with pytest.raises(LoaderStartupError, match="admitted grant"):
            verify_startup_receipt(
                roster,
                {
                    **receipt,
                    "checkpoint_readers": [{**reader, field: "wrong"}],
                },
            )
    with pytest.raises(LoaderStartupError, match="same issued writer"):
        verify_startup_receipt(
            roster,
            {
                **receipt,
                "checkpoint_readers": [
                    {**reader, "connection_id": "writer-b"}
                ],
            },
        )


def test_refuses_missing_or_uncorrelated_project_writer(startup):
    roster, receipt = startup
    with pytest.raises(LoaderStartupError, match="roster"):
        verify_startup_receipt(
            roster, {**receipt, "writers": receipt["writers"][:1]}
        )
    for field in ("database", "instance_id", "invocation_id", "mode"):
        observed = deepcopy(receipt)
        observed["writers"][0][field] = "wrong"
        with pytest.raises(LoaderStartupError, match="admitted grant"):
            verify_startup_receipt(roster, observed)
    observed = deepcopy(receipt)
    observed["writers"][1]["connection_id"] = observed["writers"][0][
        "connection_id"
    ]
    with pytest.raises(LoaderStartupError, match="same issued writer"):
        verify_startup_receipt(roster, observed)
