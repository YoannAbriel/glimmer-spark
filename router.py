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


# The hints describe tasks, never engine names. The model still verifies every token.
_HINT = "glimmer_intent"
_EDIT = re.compile(
    r"(?:^|[.!?:]\s+)(?:please\s+)?"
    r"(?:(?:(?:can|could|would)\s+you|peux[- ]tu|pouvez[- ]vous|merci de|veuillez)\s+)?"
    r"(?:please\s+)?"
    r"(?:edit|modify|update|replace|rewrite|patch(?!\s+review\b)|refactor|apply|change|fix|rename|"
    r"modifi(?:e|er|ez)|corrig(?:e|er|ez)|remplac(?:e|er|ez)|r[ée][ée]cri(?:s|re|vez)|"
    r"appliqu(?:e|er|ez)|renomm(?:e|er|ez)|chang(?:e|er|ez)|refactori(?:se|ser|sez))"
    r"\b(?!\s*(?:\(|=)|\s+(?:pas|jamais)\b)",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^(`{3,}|~{3,})")
_INLINE = re.compile(r"`+([^`]*)`+")
_DIFF = re.compile(r"^(?:diff --git |--- |@@ )")
_SOURCE = re.compile(
    r"^(?:#|//|/\*|\* |import |from \S+ import |(?:async )?(?:def|class|function|fn) |"
    r"(?:let |const |var )?[\w.]+\s*=|return |[{}])"
)


def _looks_like_edit(content):
    # Only inspect the beginning of very long inputs. Never scan the tail in
    # isolation: it may be inside an unfinished source block.
    if isinstance(content, list):
        content = "\n".join(p["text"] for p in content)
    source_size = 0
    directive = False
    fence = None
    comment = False
    diff = False
    for raw in content[:65536].splitlines():
        line = raw.strip()
        if fence:
            if len(line) >= len(fence) and not line.strip(fence[0]):
                fence = None
            else:
                source_size += len(line)
            continue
        if comment or line.startswith("/*"):
            comment = "*/" not in line
            source_size += len(line)
            continue
        opening = _FENCE.match(line)
        if opening and opening[0] not in line[opening.end() :]:
            fence = opening[0]
            continue
        if _DIFF.match(raw):
            diff = True
            continue
        if diff and raw.startswith(("+", "-", " ", "\\")):
            source_size += len(line)
            continue
        diff = False
        if raw.startswith(("    ", "\t")) or _SOURCE.match(line):
            source_size += len(line)
            continue
        # Exclude inline literals from the instruction, including quoted verbs.
        if "`" in line:
            source_size += sum(len(m[1].strip()) for m in _INLINE.finditer(line))
            line = _INLINE.sub(" ", line)
        if _EDIT.search(line):
            directive = True
    return directive and source_size >= 32


def preference(body):
    if any(
        body.get(key) for key in ("tools", "tool_choice", "functions", "function_call")
    ) or any(
        body.get(key) is not None
        for key in ("response_format", "json_schema", "grammar")
    ):
        return "generate", "constrained"
    msg = body["messages"][-1]
    if msg.get("role") != "user":
        return "generate", "non-user"
    if _HINT in body:
        return body[_HINT], body[_HINT] + "-hint"
    if _looks_like_edit(msg["content"]):
        return "edit", "edit-source"
    return "generate", "generate"


def edit_request(body):
    return preference(body)[0] == "edit"


def _route(lanes, body):
    # No await between selection and reservation. One event loop owns every lease.
    available = {lane.name: lane for lane in lanes}
    if "code6" in available or "code" in available:
        order, reason = ("code6", "code", "batch"), "tree"
    elif "batch" in available:
        order, reason = ("batch",), "shared-batch"
    else:
        intent, reason = preference(body)
        order = ("lookup", "plain") if intent == "edit" else ("plain", "lookup")
    for name in order:
        lane = available.get(name)
        if lane is None:
            continue
        if lane.active < lane.slots:
            return lane, reason
        reason = "fallback-" + reason
    return None, "busy"


def choose(lanes, body):
    return _route(lanes, body)[0]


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
        if c is None and m.get("role") == "assistant" and m.get("tool_calls"):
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
        if _HINT in body and body[_HINT] not in ("edit", "generate"):
            return error(400, "glimmer_intent must be edit or generate")
        lane, reason = _route(lanes, body)
        body.pop(_HINT, None)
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
                        "X-Glimmer-Reason": reason,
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
