"""Private HTTP surface for the Stage 1 Backend service slice."""

import json
from hmac import compare_digest

import httpx
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

RELEASE_NAMES = frozenset(
    {
        "query_run",
        "atom_lifecycle_create_update_atom",
        "atom_lifecycle_change_atom_status",
    }
)


def health_authorized(request, token):
    expected = ("Bearer " + token).encode("ascii")
    offered = request.headers.get("authorization", "").encode("latin-1")
    return compare_digest(expected, offered)


def create_app(launch_id, health_token, *, tool_port=None):
    async def health(request):
        if not health_authorized(request, health_token):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return JSONResponse({"ready": True, "launch_id": launch_id})

    routes = [Route("/health", health, methods=["GET"])]
    if tool_port is not None:
        routes.append(
            Route("/", forward_tools(tool_port), methods=["GET", "POST"])
        )
    return Starlette(routes=routes)


def _catalog_reply(reply):
    try:
        payload = reply.json()
        if reply.status_code == 200:
            entries = payload["tools"]
            if (
                not isinstance(entries, list)
                or len(entries) != len(RELEASE_NAMES)
                or {entry["name"] for entry in entries} != RELEASE_NAMES
            ):
                raise ValueError("Invalid Stage 1 catalog")
        return JSONResponse(payload, status_code=reply.status_code)
    except KeyError, TypeError, ValueError:
        return JSONResponse({"error": "catalog_unavailable"}, status_code=502)


def _check_query_reply(receipt, exchange, result, selection):
    target = dict(selection)
    if (
        len(selection.multi_items()) != 2
        or target.keys() != {"root", "instance"}
        or not target["root"].startswith("/")
        or not target["instance"]
        or receipt != target
        or result.get("query_id") != exchange
    ):
        raise ValueError("uncorrelated query response")


def _invocation_reply(payload, status, invocation, selection):
    receipt = payload.pop("_selected_project", None)
    if status != 200:
        return JSONResponse(payload, status_code=status)
    exchange = invocation.get("exchange_id")
    result = payload.get("result")
    if (
        not isinstance(exchange, str)
        or not exchange
        or payload.get("exchange_id") != exchange
        or not isinstance(result, dict)
    ):
        raise ValueError("uncorrelated invocation response")
    if invocation.get("name") == "query_run":
        _check_query_reply(receipt, exchange, result, selection)
    return JSONResponse({"exchange_id": exchange, "result": result})


def forward_tools(port):
    """Relay calls without setting a deadline for Runtime settlement."""

    async def tools(request):
        if request.method == "POST":
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > 32 * 1024:
                    return JSONResponse(
                        {"error": "invalid_input"}, status_code=400
                    )
        else:
            body = None
        headers = {
            "Authorization": request.headers.get("authorization", ""),
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(trust_env=False, timeout=None) as client:  # noqa: S113
            try:
                reply = await client.request(
                    request.method,
                    f"http://127.0.0.1:{port}/",
                    params=request.url.query,
                    headers=headers,
                    content=bytes(body) if body is not None else None,
                )
            except httpx.RequestError:
                kind = (
                    "catalog_unavailable"
                    if body is None
                    else "outcome_unknown"
                )
                return JSONResponse({"error": kind}, status_code=502)
        if request.method != "POST":
            return _catalog_reply(reply)
        exchange = None
        try:
            if not isinstance(body, bytearray):
                raise TypeError("missing invocation body")
            invocation = json.loads(body)
            exchange = invocation.get("exchange_id")
            return _invocation_reply(
                reply.json(),
                reply.status_code,
                invocation,
                request.query_params,
            )
        except AttributeError, KeyError, TypeError, ValueError:
            return JSONResponse(
                {"error": "delivery", "exchange_id": exchange}, status_code=422
            )

    return tools
