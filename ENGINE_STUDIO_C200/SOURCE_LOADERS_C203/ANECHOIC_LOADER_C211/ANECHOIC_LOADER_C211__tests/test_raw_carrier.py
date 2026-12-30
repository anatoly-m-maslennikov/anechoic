"""Contract tests for C211's bytes-to-header-and-Markdown boundary."""

import re
import traceback
from pathlib import Path

import pytest

from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._capture import (
    capture_carriers,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._raw_carrier import (
    CarrierError,
    decode_raw_carrier,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._staging import (
    stage_transaction,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    Change,
    LoadRequest,
    Scope,
)


def test_raw_markdown_is_written_exactly_and_legacy_layout_refuses_it():
    duckdb = pytest.importorskip("duckdb")
    request = LoadRequest(
        "a",
        Scope("p", "r", "i"),
        "watch",
        "g",
        None,
        "foreground",
        ("/p",),
        (Change("created", "/p/AN-one.md"),),
    )
    body = "Before headings\r\n## Repeat\r\n## Repeat\r\n  "
    captured = capture_carriers(
        request,
        lambda _: b"---\r\nkey: value\r\n---\r\n" + body.encode(),
        raw_markdown=True,
    )
    operations = stage_transaction(
        request, captured.changes, raw_markdown=captured.raw_markdown
    )
    legacy = duckdb.connect(":memory:")
    legacy.execute("CREATE SCHEMA anechoic_loader")
    legacy.execute("CREATE TABLE anechoic_loader.stg_atoms (content JSON)")
    with pytest.raises(duckdb.Error, match="explicit STG schema transition"):
        legacy.execute(*operations[0])

    db = duckdb.connect(":memory:")
    db.execute("CREATE SCHEMA anechoic_loader")
    ddl = next(
        (
            Path(__file__).resolve().parents[4]
            / "_anechoic_anechoic/ENGINE_STUDIO_C200/SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211/02_ready"
        ).glob("AN-S-5853-*.md")
    )
    sql = re.search(r"```sql\n(.*?)\n```", ddl.read_text(), re.S)
    assert sql is not None
    db.execute(sql[1])
    db.execute(
        "CREATE TABLE anechoic_loader.stg_ops_load_attempts (attempt_id VARCHAR, status VARCHAR, generation VARCHAR, generation_no UBIGINT, retained BOOLEAN)"
    )
    db.execute(
        "INSERT INTO anechoic_loader.stg_ops_load_attempts VALUES ('a', 'started', NULL, NULL, false)"
    )
    db.execute("BEGIN")
    for sql, params in operations:
        db.execute(sql, params)
    db.execute("COMMIT")
    assert db.execute(
        "SELECT content FROM anechoic_loader.stg_atoms"
    ).fetchone() == (body,)


@pytest.mark.parametrize(
    "opening_eol,closing_eol",
    [(b"\n", b"\n"), (b"\r\n", b"\r\n"), (b"\r\n", b"\n"), (b"\n", b"\r\n")],
)
def test_decodes_json_values_and_keeps_all_markdown_bytes(
    opening_eol, closing_eol
):
    header = (
        b'custom: {enabled: true, values: [42, 1.25, null, "2026-12-30"]}\r\n'
    )
    body = (
        "\r\n  Café before heading  \r\n## Repeat\r\n\r\n## Repeat\n---\r\n \t"
    )
    result = decode_raw_carrier(
        b"---"
        + opening_eol
        + header
        + b"---"
        + closing_eol
        + body.encode("utf-8")
    )
    assert result.header == {
        "custom": {"enabled": True, "values": [42, 1.25, None, "2026-12-30"]}
    }
    assert result.content.encode("utf-8") == body.encode("utf-8")


@pytest.mark.parametrize("body", ["no heading", "\u00a0", "body\rwithout LF"])
def test_accepts_empty_mapping_and_nonblank_markdown_without_headings(body):
    result = decode_raw_carrier(b"---\n{}\n---\n" + body.encode("utf-8"))
    assert result.header == {}
    assert result.content == body


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xef\xbb\xbf---\n{}\n---\nbody",
        b"\n---\n{}\n---\nbody",
        b" ---\n{}\n---\nbody",
        b"--- \n{}\n---\nbody",
        b"---\r{}\n---\nbody",
        b"---\n{}\n ---\nbody",
        b"---\n{}\n--- # close\nbody",
        b"---\n{}\n--- \r\nbody",
        b"---\n{}\n---\rbody",
        b"---\n{}\xe2\x80\xa8---\nbody",
    ],
)
def test_requires_exact_delimiter_lines(raw):
    with pytest.raises(CarrierError) as caught:
        decode_raw_carrier(raw)
    assert caught.value.code == "CARRIER_INVALID"
    assert str(caught.value) == "Expected opening and closing YAML delimiters"


@pytest.mark.parametrize(
    "raw,code,message",
    [
        (
            b"---\n{}\n---\n\xff",
            "CARRIER_INVALID",
            "Carrier is not valid UTF-8",
        ),
        (b"---\n---\nbody", "YAML_INVALID", "YAML header is missing"),
        (
            b"---\r\n \t\r\n---\r\nbody",
            "YAML_INVALID",
            "YAML header is missing",
        ),
        (b"---\n{}\n---", "CARRIER_INVALID", "Markdown body is missing"),
        (b"---\n{}\n---\n", "CARRIER_INVALID", "Markdown body is missing"),
        (
            b"---\n{}\n---\r\n \t\r\n\v\f",
            "CARRIER_INVALID",
            "Markdown body is missing",
        ),
    ],
)
def test_reports_encoding_and_blank_payload_faults(raw, code, message):
    with pytest.raises(CarrierError) as caught:
        decode_raw_carrier(raw)
    assert caught.value.code == code
    assert str(caught.value) == message


@pytest.mark.parametrize(
    "header,code",
    [
        (b"# comment only", "YAML_INVALID"),
        (b"[one, two]", "YAML_INVALID"),
        (b"{}\n--- {}", "YAML_INVALID"),
        (b"{a: 1, a: 2}", "YAML_DUPLICATE_KEY"),
        (b'outer: [{a: 1, "a": 2}]', "YAML_DUPLICATE_KEY"),
        (b"outer: [{true: 1}]", "YAML_INVALID"),
        (b"a: &anchor [*anchor]", "YAML_UNSUPPORTED"),
        (b"outer: {<<: {x: 1}}", "YAML_UNSUPPORTED"),
        (b"a: " + b"[" * 65 + b"]" * 65, "YAML_UNSUPPORTED"),
        (b"a: {nested: .nan}", "YAML_INVALID"),
        (b"a: [.inf]", "YAML_INVALID"),
        (b"a: 2026-12-30", "YAML_INVALID"),
        (b"a: !!binary YQ==", "YAML_INVALID"),
        (b"a: !!set {x: null}", "YAML_INVALID"),
        (b"a: !!omap []", "YAML_INVALID"),
        (b"a: !!pairs [{x: 1}]", "YAML_INVALID"),
        (b"a: !!bool maybe", "YAML_INVALID"),
        (b"a: !!int ''", "YAML_INVALID"),
        (b"a: !!null not-null", "YAML_INVALID"),
        (b'a: "\\uD800"', "YAML_INVALID"),
        (b"a: !!python/name:builtins.print", "YAML_INVALID"),
    ],
)
def test_rejects_ambiguous_and_non_json_yaml(header, code):
    with pytest.raises(CarrierError) as caught:
        decode_raw_carrier(b"---\n" + header + b"\n---\nbody")
    assert caught.value.code == code


def test_does_not_expose_parser_details_or_emit_diagnostics(capsys):
    raw = b"---\nprivate-header: [\n---\nprivate-body"
    with pytest.raises(CarrierError) as caught:
        decode_raw_carrier(raw)
    error = caught.value
    assert error.code == "YAML_INVALID"
    assert str(error) == "YAML header is not valid JSON-compatible YAML"
    rendered = "".join(traceback.format_exception(error))
    assert "private-header" not in rendered
    assert "private-body" not in rendered
    assert capsys.readouterr() == ("", "")
