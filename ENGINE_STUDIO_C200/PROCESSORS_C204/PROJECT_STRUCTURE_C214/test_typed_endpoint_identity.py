"""Focused tests for the literal C214 endpoint identity decoder."""

import pytest

from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_STRUCTURE_C214.typed_endpoint_identity import (
    decode_typed_endpoint,
)

SOURCE = "endpoint.md"
ERROR = r"Unsupported C214.* at endpoint\.md"
PREAMBLE = """import C201
import RuntimeHashDiscoveryPerBuilder

open FormalSpec Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (EndpointIdentity FormalTrigger)
open Anechoic.Programmatic.RuntimeHashDiscovery (ReadHashes)"""
IDENTITY = (
    "def endpoint_identity : EndpointIdentity := "
    '⟨.engineRuntime, "find_pending_formal_work", some .background⟩'
)
ENDPOINT_ID = 'def endpoint_id : String := "EP15"'


def body(preamble=PREAMBLE, identity=IDENTITY, endpoint_id=ENDPOINT_ID):
    return f"```lean\n{preamble}\n\n{identity}\n{endpoint_id}\n```"


def test_selective_open_with_multiple_names():
    assert decode_typed_endpoint(body(), SOURCE) == {
        "id": "EP15",
        "name": "find_pending_formal_work",
        "owner": "C201",
        "flow": "background",
    }


def test_architecture_owner():
    identity = (
        "def endpoint_identity : EndpointIdentity := "
        '⟨.architecture, "publishToBeGraph", some .background⟩'
    )
    assert decode_typed_endpoint(
        body(
            "import C215\nopen Anechoic.Programmatic Anechoic.Programmatic.Endpoint",
            identity,
            'def endpoint_id : String := "EP27"',
        ),
        SOURCE,
    ) == {
        "id": "EP27",
        "name": "publishToBeGraph",
        "owner": "C215",
        "flow": "background",
    }


@pytest.mark.parametrize(
    "statement",
    [
        "import C201 (First Second)",
        "open First Second (Third Fourth)",
        "open First (Second, Third)",
        "open First in",
        "open First (Second Third) in",
        "#eval IO.println 1",
    ],
)
def test_rejects_unsupported_preamble_statements(statement):
    with pytest.raises(ValueError, match=ERROR):
        decode_typed_endpoint(
            body(preamble=f"{PREAMBLE}\n{statement}"), SOURCE
        )


@pytest.mark.parametrize(
    ("literal", "replacement"),
    [
        (" : EndpointIdentity", " : OtherIdentity"),
        (".engineRuntime", ".unknownOwner"),
        ("some .background", "some .unknownFlow"),
        ('"find_pending_formal_work"', "computedName"),
        ('"EP15"', '"EPabc"'),
        ('"EP15"', '"EP" ++ "15"'),
    ],
)
def test_rejects_nonliteral_or_unknown_identity_fields(literal, replacement):
    with pytest.raises(ValueError, match=ERROR):
        decode_typed_endpoint(body().replace(literal, replacement), SOURCE)
