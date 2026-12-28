"""Private HTTP surface for the Stage 1 Backend service slice."""

import json
from hmac import compare_digest
from posixpath import isabs

import httpx
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route


def health_authorized(request, token):
    expected = ("Bearer " + token).encode("ascii")
    offered = request.headers.get("authorization", "").encode("latin-1")
    return compare_digest(expected, offered)


def create_app(launch_id, health_token, readiness_port=None):
    async def health(request):
        if not health_authorized(request, health_token):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return JSONResponse({"ready": True, "launch_id": launch_id})

    routes = [Route("/health", health, methods=["GET"])]
    if readiness_port is not None:
        routes.extend(
            [
                Route(
                    "/project-readiness",
                    project_readiness_endpoint(readiness_port),
                    methods=["GET"],
                ),
                Route(
                    "/", forward_tools(readiness_port), methods=["GET", "POST"]
                ),
            ]
        )
    return Starlette(routes=routes)


def project_readiness_endpoint(port):
    """Relay Project readiness without deciding it on behalf of Runtime."""

    async def readiness(request):
        headers = {"Authorization": request.headers.get("authorization", "")}
        async with httpx.AsyncClient(trust_env=False, timeout=None) as client:  # noqa: S113
            try:
                result = await client.get(
                    f"http://127.0.0.1:{port}/project-readiness",
                    params=request.url.query,
                    headers=headers,
                )
                return JSONResponse(
                    result.json(), status_code=result.status_code
                )
            except httpx.RequestError, ValueError:
                return JSONResponse(
                    {"error": "runtime_unavailable"}, status_code=503
                )

    return readiness


def _query_reply(payload, status, exchange, selection):
    receipt = payload.pop("_selected_project", None)
    if status != 200:
        return JSONResponse(payload, status_code=status)

    target = dict(selection)
    result = payload.get("result")
    if (
        len(selection.multi_items()) != 2
        or target.keys() != {"root", "instance"}
        or not isabs(target["root"])
        or not target["instance"]
        or receipt != target
        or not isinstance(exchange, str)
        or not exchange
        or payload.get("exchange_id") != exchange
        or not isinstance(result, dict)
        or result.get("query_id") != exchange
    ):
        raise ValueError("uncorrelated query response")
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
                return JSONResponse(
                    {"error": "outcome_unknown"}, status_code=502
                )
        if request.method != "POST":
            return Response(
                reply.content,
                status_code=reply.status_code,
                media_type="application/json",
            )
        exchange = None
        try:
            if not isinstance(body, bytearray):
                raise TypeError("missing invocation body")
            invocation = json.loads(body)
            exchange = invocation.get("exchange_id")
            payload = reply.json()
            if invocation.get("name") != "query_run":
                return JSONResponse(payload, status_code=reply.status_code)
            return _query_reply(
                payload, reply.status_code, exchange, request.query_params
            )
        except AttributeError, KeyError, TypeError, ValueError:
            return JSONResponse(
                {"error": "delivery", "exchange_id": exchange}, status_code=422
            )

    return tools
