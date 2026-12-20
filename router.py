"""Small, loopback-only Chat Completions gateway for local text engines."""

import asyncio
import re
from dataclasses import dataclass

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, web


@dataclass
class Lane:
    name: str
    port: int
    slots: int
    active: int = 0


def edit_request(body):
    if any(
        body.get(key)
        for key in (
            "tools",
            "tool_choice",
            "functions",
            "response_format",
            "json_schema",
            "grammar",
        )
    ):
        return False
    msg = body["messages"][-1]
    content = msg.get("content")
    return (
        msg.get("role") == "user"
        and isinstance(content, str)
        and len(content) >= 256
        and "```" in content
        and re.search(
            r"\b(edit|modify|update|replace|replacements?|rewrite|patch|refactor|apply|modifie|corrige|remplace|réécris)\b",
            content,
            re.IGNORECASE,
        )
        is not None
    )


def choose(lanes, body):
    # No await between selection and reservation. One event loop owns every lease.
    order = (
        ("code6", "code", "lookup", "plain", "batch")
        if edit_request(body)
        else ("code6", "code", "plain", "batch", "lookup")
    )
    free = {lane.name: lane for lane in lanes if lane.active < lane.slots}
    return next((free[n] for n in order if n in free), None)


def error(status, message):
    return web.json_response(
        {"error": {"message": message, "type": "local_gateway_error", "code": status}},
        status=status,
        headers={"Retry-After": "1"} if status == 429 else {},
    )


def valid(body):
    if (
        not isinstance(body, dict)
        or not isinstance(body.get("messages"), list)
        or not body["messages"]
    ):
        return False
    if body.get("n", 1) != 1 or not isinstance(body.get("stream", False), bool):
        return False
    for m in body["messages"]:
        if not isinstance(m, dict) or not isinstance(m.get("role"), str):
            return False
        c = m.get("content")
        if c is None and m.get("tool_calls"):
            continue
        if (
            isinstance(c, list)
            and c
            and all(
                isinstance(p, dict)
                and p.get("type") == "text"
                and isinstance(p.get("text"), str)
                for p in c
            )
        ):
            continue
        if not isinstance(c, str):
            return False
    return True


def create_app(lanes, alias):
    app = web.Application(client_max_size=4 * 1024 * 1024)
    session = None

    async def lifecycle(_):
        nonlocal session
        async with ClientSession(
            cookie_jar=DummyCookieJar(),
            trust_env=False,
            timeout=ClientTimeout(total=900, sock_connect=5),
        ) as session:
            yield

    app.cleanup_ctx.append(lifecycle)

    async def health(_):
        return web.json_response(
            {
                "status": "ok",
                "engines": [
                    {"route": x.name, "slots": x.slots, "active": x.active}
                    for x in lanes
                ],
            }
        )

    async def models(_):
        return web.json_response(
            {
                "object": "list",
                "data": [
                    {"id": alias, "object": "model", "owned_by": "local", "created": 0}
                ],
            }
        )

    async def chat(request):
        if request.headers.get("Origin") or request.content_type != "application/json":
            return error(403, "Use a local JSON client without a browser origin")
        try:
            body = await request.json()
        except (ValueError, UnicodeError, RecursionError):
            return error(400, "Invalid JSON")
        if not valid(body):
            return error(400, "Expected text chat messages and one completion")
        if body.get("model", "auto") not in ("auto", alias):
            return error(404, "Unknown model")
        body["model"] = alias
        lane = choose(lanes, body)
        if lane is None:
            return error(429, "All slots are busy")
        lane.active += 1
        started = False
        try:
            async with session.post(
                f"http://127.0.0.1:{lane.port}/v1/chat/completions",
                json=body,
                allow_redirects=False,
            ) as upstream:
                if 300 <= upstream.status < 400:
                    return error(502, "Unexpected backend redirect")
                out = web.StreamResponse(
                    status=upstream.status,
                    headers={
                        "Content-Type": upstream.headers.get(
                            "Content-Type", "application/json"
                        ),
                        "X-Glimmer-Route": lane.name,
                        "Cache-Control": "no-store",
                    },
                )
                await out.prepare(request)
                started = True
                async for chunk in upstream.content.iter_any():
                    await out.write(chunk)
                await out.write_eof()
                return out
        except (TimeoutError, ClientError, ConnectionError) as exc:
            if started:
                if request.transport:
                    request.transport.close()
                raise
            return error(
                504 if isinstance(exc, asyncio.TimeoutError) else 502,
                "Local backend unavailable",
            )
        finally:
            lane.active -= 1

    app.router.add_get("/health", health)
    app.router.add_get("/v1/models", models)
    app.router.add_post("/v1/chat/completions", chat)
    return app
