"""Check the launched local Studio image without printing Project credentials."""

import argparse
import csv
import io
import json
import subprocess
from functools import partial
from pathlib import Path, PurePosixPath

import httpx

from .stage1_effect_cases import Stage1EffectCases

CREATE = "atom_lifecycle_create_update_atom"
STATUS = "atom_lifecycle_change_atom_status"
REQUIRED_TOOLS = {"query_run", CREATE, STATUS}
STUDIO_CARRIER = Path(
    "_anechoic_anechoic/01_TIER_1_ARCHITECTURE/AN-S-3039-SWE-COMPONENT_DECLARATION--declare-engine-studio.md"
)
EFFECT_TRANSPORT_TIMEOUT = httpx.Timeout(
    connect=5.0, read=None, write=5.0, pool=5.0
)


def rpc_result(reply, operation):
    body = reply.json()
    if "error" in body:
        raise RuntimeError(f"{operation}: {body['error']}")
    return body["result"]


def check_tool_catalog(request):
    listing = rpc_result(request("tools/list", number=4), "tools/list")
    names = [tool["name"] for tool in listing["tools"]]
    if set(names) != REQUIRED_TOOLS or len(names) != len(REQUIRED_TOOLS):
        raise RuntimeError(
            "Studio MCP catalog differs from the exact release tool set"
        )
    print(
        "PASS Studio advertises exactly query_run and both Atom lifecycle tools"
    )


def _checked_csv_file(project_root, payload, columns, rows):
    if not isinstance(project_root, Path):
        raise TypeError(
            "CSV verification requires the explicit host Project root"
        )
    root = project_root.resolve(strict=True)
    if not root.is_dir():
        raise RuntimeError("CSV verification Project root is not a directory")
    if not isinstance(payload, dict) or set(payload) != {"result_file"}:
        raise RuntimeError(
            "query_run CSV reply included inline or extra result data"
        )
    result_file = payload["result_file"]
    if not isinstance(result_file, dict) or set(result_file) != {
        "path",
        "format",
    }:
        raise RuntimeError("query_run CSV result-file reply is malformed")
    relative, result_format = result_file["path"], result_file["format"]
    if (
        not isinstance(relative, str)
        or not isinstance(result_format, str)
        or result_format != "csv"
        or relative.startswith("/")
        or "\\" in relative
    ):
        raise RuntimeError(
            "query_run CSV result-file path or format is invalid"
        )
    path = root / relative
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as error:
        raise RuntimeError(
            "query_run CSV file is outside the selected Project"
        ) from error
    if (
        resolved != path
        or path.parent != root / ".anechoic_tmp" / "query_results"
        or path.suffix != ".csv"
    ):
        raise RuntimeError(
            "query_run CSV result-file path is not an exact Project file"
        )
    try:
        raw = path.read_bytes()
        actual = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
    except (OSError, UnicodeError, csv.Error) as error:
        raise RuntimeError(
            "query_run CSV result file is not readable UTF-8 CSV"
        ) from error
    if actual != [columns, *rows]:
        raise RuntimeError(
            "query_run CSV result file differs from the generated fixture"
        )
    return path, raw


def _query_artifact_entries(project_root):
    directory = project_root / ".anechoic_tmp" / "query_results"
    try:
        return tuple(sorted(entry.name for entry in directory.iterdir()))
    except FileNotFoundError:
        return None


def _check_inline_rows(request, tool, arguments, expected, *, number):
    result = rpc_result(
        request(
            "tools/call",
            number=number,
            params={
                "name": tool,
                "arguments": arguments,
            },
        ),
        tool,
    )
    payload = result.get("structuredContent")
    if (
        result.get("isError", False)
        or not isinstance(payload, dict)
        or payload.get("rows") != expected
        or payload.get("column_count") != 1
        or not isinstance(payload.get("query_id"), str)
        or not payload["query_id"].strip()
        or payload.get("has_more") is not False
        or "result_file" in payload
        or "saved_query_id" in payload
    ):
        raise RuntimeError(
            "query_run did not return the exact selected Project rows inline"
        )


def check_project_query(request, basis):
    """Native startup controls compare the DB to their independently known Model."""
    _check_inline_rows(
        request,
        "query_run",
        {
            "sql": "WITH model AS (SELECT basis FROM canon.mrt_model) "
            "SELECT basis || repeat('é', 2048) AS basis FROM model",
            "result_format": "json_matrix",
        },
        [[basis + "é" * 2048]],
        number=5,
    )


def project_declaration(project_root):
    declarations = [
        path
        for path in project_root.glob("*-PROJECT_DECLARATION--*.md")
        if path.is_file() and not path.is_symlink()
    ]
    if len(declarations) != 1:
        raise RuntimeError(
            "Expected one direct Project Declaration for the query oracle"
        )
    return declarations[0].name


def _verify_inline_query(request, wire_root, stage1_cases, project_root):
    if project_root is None:
        raise RuntimeError(
            "Generated inline query check requires the mounted Project root"
        )
    declaration = project_declaration(project_root)
    expected = str(PurePosixPath(wire_root) / declaration) + "é" * 2048
    if len(expected.encode("utf-8")) <= 4096:
        raise RuntimeError(
            "Stage 1 inline oracle must exceed 4096 UTF-8 bytes"
        )
    sql = """
        WITH projected AS (
            SELECT "Header.Carrier.File.Path" AS path
            FROM atom_processor.mrt_atoms
            WHERE "Header.Revision.status" = 'active'
              AND "Header.Directive.Template" = 'project_declaration'
        )
        SELECT path || repeat('é', 2048) FROM projected CROSS JOIN canon.mrt_model
        QUALIFY length(string_split(path, '/')) = min(length(string_split(path, '/'))) OVER ()
    """
    arguments = {"sql": sql, "result_format": "json_matrix"}
    case = stage1_cases.next_case()
    if (
        case is None
        or case["input_variant"] != "query.inline_read_only"
        or case["endpoint_binding"]["public_tool"] != "query_run"
    ):
        raise RuntimeError("Generated trace did not select the query oracle")
    before = _query_artifact_entries(project_root)
    tool = stage1_cases.dispatch(case, arguments)
    _check_inline_rows(request, tool, arguments, [[expected]], number=5)
    if _query_artifact_entries(project_root) != before:
        raise RuntimeError(
            "Stage 1 inline query changed the Project query artifact inventory"
        )
    stage1_cases.verified_effect()
    print(
        "PASS query_run returned the selected Project Declaration and more than 4 KiB inline"
    )


def check_peer_absence(atom_ids, request, *, peer_root, wire_root):
    declaration = project_declaration(peer_root)
    expected = sorted(
        [str(PurePosixPath(wire_root) / path)]
        for path in (declaration, STUDIO_CARRIER.as_posix())
    )
    _check_inline_rows(
        request,
        "query_run",
        {
            "sql": 'SELECT "Header.Carrier.File.Path" FROM atom_processor.mrt_atoms ORDER BY 1',
            "result_format": "json_matrix",
        },
        expected,
        number=7,
    )
    for carrier in peer_root.rglob("*.md"):
        if any(
            carrier.name.startswith((f"{atom_id}-", f"{atom_id}@"))
            for atom_id in atom_ids
        ):
            raise RuntimeError(
                "Peer Project contains an Atom authored in another Project"
            )
    print("PASS peer Project has its own declaration and no authored Atom IDs")


def session_bindings(session, roots, *, expected_port=None):
    if not isinstance(session, dict) or set(session) != {"port", "projects"}:
        raise RuntimeError("Launcher did not return a transport session")
    port, projects = session["port"], session["projects"]
    if (
        type(port) is not int
        or not 1 <= port <= 65535
        or (expected_port is not None and port != expected_port)
    ):
        raise RuntimeError("Launcher did not return its issued transport port")
    if not isinstance(projects, list) or len(projects) != len(roots):
        raise RuntimeError(
            "Launcher did not return the exact intended Projects"
        )
    bindings = {}
    for project in projects:
        if (
            not isinstance(project, dict)
            or set(project) != {"root", "instance", "token"}
            or not all(
                isinstance(value, str) and value for value in project.values()
            )
        ):
            raise RuntimeError(
                "Launcher did not return an exact Project transport binding"
            )
        bindings[project["root"]] = project
    if set(bindings) != set(roots) or len(
        {row["instance"] for row in projects}
    ) != len(roots):
        raise RuntimeError(
            "Launcher did not return the exact independent Projects"
        )
    return bindings


def check(
    container,
    url,
    *,
    fixture=None,
    require_tools=False,
    stage1_effect_cases=None,
    effect_receipt=None,
):
    if require_tools != (stage1_effect_cases is not None):
        raise ValueError(
            "Tool-effect smoke requires one validated generated Stage 1 plan"
        )
    if (stage1_effect_cases is None) != (effect_receipt is None):
        raise ValueError(
            "Tool-effect smoke requires a receipt path for its generated plan"
        )
    cases = (
        Stage1EffectCases.load(stage1_effect_cases)
        if stage1_effect_cases is not None
        else None
    )
    docker = ["docker", "--context", "orbstack"]
    raw = subprocess.check_output(
        [*docker, "exec", container, "cat", "/var/lib/anechoic/session.json"]
    )
    bindings = session_bindings(
        json.loads(raw), {"/project", "/peer"}, expected_port=8000
    )
    project, peer = bindings["/project"], bindings["/peer"]
    effects = peer_root = None
    if require_tools:
        from .local_mcp_atom_effects import check_atom_effects

        if fixture is None or not fixture.is_dir():
            raise ValueError(
                "The packaged Atom effect probe needs the disposable host fixture"
            )
        peer_root = fixture.parent / "peer"
        if not peer_root.is_dir():
            raise ValueError(
                "The packaged Atom effect probe needs the disposable peer fixture"
            )
        effects = partial(check_atom_effects, fixture, stage1_cases=cases)
    ids = check_session(
        project,
        url,
        check_local_effects=effects,
        stage1_cases=cases,
        project_host_path=fixture,
    )
    check_session(
        peer,
        url,
        require_tools=require_tools,
        check_local_effects=partial(
            check_peer_absence,
            ids,
            peer_root=peer_root,
            wire_root=peer["root"],
        )
        if peer_root is not None
        else None,
    )
    if cases is not None:
        if effect_receipt is None:
            raise RuntimeError("Validated Stage 1 plan has no receipt path")
        with Path(effect_receipt).open("x", encoding="utf-8") as receipt:
            json.dump(cases.receipt(), receipt, sort_keys=True)
            receipt.write("\n")


def _check_session_effects(
    request, project, stage1_cases, check_local_effects, project_host_path
):
    if stage1_cases is None:
        return (
            None
            if check_local_effects is None
            else check_local_effects(request)
        )
    if check_local_effects is None:
        raise RuntimeError("Generated Stage 1 trace has no lifecycle oracle")
    _verify_inline_query(
        request, project["root"], stage1_cases, project_host_path
    )
    return check_local_effects(request)


def check_session(
    project,
    url,
    *,
    require_tools=False,
    check_local_effects=None,
    stage1_cases=None,
    project_host_path=None,
):
    """Use the issued transport; an in-flight operation is never replayed.

    The native startup case imports this helper as `_check_ready_session`.
    """
    if stage1_cases is not None and len(stage1_cases.cases) != 5:
        raise RuntimeError(
            "Expected exactly five generated Stage 1 effect cases"
        )
    headers = {
        "Authorization": f"Bearer {project['token']}",
        "Accept": "application/json, text/event-stream",
    }
    with httpx.Client(
        base_url=url, trust_env=False, timeout=EFFECT_TRANSPORT_TIMEOUT
    ) as client:

        def request(method, *, params=None, number=None):
            data = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                data["params"] = params
            if number is not None:
                data["id"] = number
            return client.post(
                "/mcp",
                headers=headers,
                json=data,
                params={
                    "root": project["root"],
                    "instance": project["instance"],
                },
            ).raise_for_status()

        reply = request(
            "initialize",
            number=1,
            params={
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "local-smoke", "version": "1"},
            },
        )
        result = reply.json()["result"]
        assert result["serverInfo"]["name"] == "ANECHOIC Studio"
        headers["Mcp-Session-Id"] = reply.headers["Mcp-Session-Id"]
        headers["MCP-Protocol-Version"] = result["protocolVersion"]
        assert request("notifications/initialized").status_code == 202
        assert rpc_result(request("ping", number=2, params={}), "ping") == {}
        if require_tools or check_local_effects is not None:
            check_tool_catalog(request)
        observed = _check_session_effects(
            request,
            project,
            stage1_cases,
            check_local_effects,
            project_host_path,
        )
    if stage1_cases is not None:
        stage1_cases.complete()
    print("PASS Studio MCP initialize, notifications/initialized, and ping")
    return observed


_check_ready_session = check_session


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    parser.add_argument(
        "url", help="Host loopback HTTP URL of the published container port"
    )
    parser.add_argument(
        "--require-tools",
        action="store_true",
        help="Require the Studio tools and real effects",
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        help="Disposable host directory mounted at /project",
    )
    parser.add_argument(
        "--effect-cases",
        type=Path,
        help="Generated checked Stage 1 effect-case plan for --require-tools",
    )
    parser.add_argument(
        "--effect-receipt",
        type=Path,
        help="Fresh receipt written only after every generated effect verifies",
    )
    args = parser.parse_args()
    if args.require_tools != (args.effect_cases is not None):
        parser.error("--require-tools requires --effect-cases")
    if (args.effect_cases is None) != (args.effect_receipt is None):
        parser.error("--effect-cases requires --effect-receipt")
    check(
        args.container,
        args.url,
        fixture=args.fixture,
        require_tools=args.require_tools,
        stage1_effect_cases=(
            args.effect_cases.resolve(strict=True)
            if args.effect_cases is not None
            else None
        ),
        effect_receipt=args.effect_receipt,
    )
