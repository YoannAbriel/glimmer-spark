"""Serve the experimental repair agent for one trusted Python repository."""

import argparse
import asyncio
import hmac
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

from aiohttp import web

import quality
from evaluation import suite

from .agent import looks_comment_only
from .propose import call_modes, repository, valid_issue
from .run import trial

MODEL = "glimmer-repair"


def issue_from(data, profiles):
    if not isinstance(data, dict) or set(data) - {
        "model",
        "messages",
        "stream",
        "temperature",
    }:
        raise ValueError
    messages = data.get("messages")
    if (
        not isinstance(data.get("model"), str)
        or data["model"] not in profiles
        or isinstance(data.get("temperature"), bool)
        or data.get("temperature", 0) != 0
        or type(data.get("stream", False)) is not bool
        or not isinstance(messages, list)
        or len(messages) != 1
        or not isinstance(messages[0], dict)
        or set(messages[0]) != {"role", "content"}
        or messages[0]["role"] != "user"
        or not valid_issue(messages[0]["content"])
    ):
        raise ValueError
    issue = messages[0]["content"]
    issue.encode("utf-8")
    return issue


def response(result, revision, stream, profile, model=MODEL):
    content = result["diff"]
    meta = {
        "id": "chatcmpl-" + uuid.uuid4().hex,
        "created": int(time.time()),
        "model": model,
        "repair": {
            "revision": revision,
            "profile": profile,
            "route": result.get("route", profile),
            "calls": call_modes(result)
            if profile != "direct"
            else ["direct"] * len(result["calls"]),
            "seconds": result["elapsed"],
            "applied": False,
            "tested": False,
        },
    }
    message = {"role": "assistant", "content": content}
    if not stream:
        return web.json_response(
            {
                **meta,
                "object": "chat.completion",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
            }
        )

    # Emit only a complete, parsed diff. Never stream intermediate model text.
    def chunk(delta, reason):
        return (
            "data: "
            + json.dumps(
                {
                    **meta,
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
                }
            )
            + "\n\n"
        )

    return web.Response(
        content_type="text/event-stream",
        text=chunk(message, None) + chunk({}, "stop") + "data: [DONE]\n\n",
    )


def app(revision, generate, token, profile="reopen"):
    if (
        len(token) < 32
        or not token.isascii()
        or not token.isprintable()
        or token.strip() != token
    ):
        raise ValueError(
            "Set GLIMMER_REPAIR_TOKEN to a random ASCII token of at least 32 characters."
        )
    auth = ("Bearer " + token).encode()
    active = None
    profiles = {MODEL: profile}
    if profile in {"reopen", "cap512"}:
        profiles["glimmer-repair-reason"] = "fast"

    def error(status, message):
        return web.json_response({"error": {"message": message}}, status=status)

    @web.middleware
    async def authorize(request, handler):
        if not hmac.compare_digest(
            request.headers.get("Authorization", "").encode("utf8", "replace"), auth
        ):
            return error(401, "Bearer token required.")
        return await handler(request)

    async def models(request):
        return web.json_response(
            {
                "object": "list",
                "data": [
                    {"id": alias, "object": "model", "owned_by": "local"}
                    for alias in profiles
                ],
            }
        )

    def run(issue, mode):
        try:
            return generate(issue, mode)
        except SystemExit as exc:
            # The lab guard uses SystemExit when the shared service becomes busy.
            raise RuntimeError("Lab stopped") from exc

    async def complete(request):
        nonlocal active
        if request.content_type != "application/json":
            return error(415, "Send JSON.")
        try:
            data = await request.json()
            issue = issue_from(data, profiles)
            mode = profiles[data["model"]]
        except (ValueError, RecursionError):
            return error(
                400,
                "Use glimmer-repair with one plain user message and temperature zero.",
            )
        if active is not None and not active.done():
            return error(429, "A repair is in progress.")
        active = asyncio.create_task(asyncio.to_thread(run, issue, mode))
        try:
            result = await asyncio.shield(active)
        except (
            RuntimeError,
            ValueError,
            OSError,
            KeyError,
            IndexError,
            TypeError,
            subprocess.SubprocessError,
        ):
            return error(503, "Generation unavailable.")
        if not result["diff"] or looks_comment_only(result["diff"]):
            return error(
                422, "No usable edit. Try a shorter issue with a specific location."
            )
        return response(
            result, revision, data.get("stream", False), mode, data["model"]
        )

    async def finish(application):
        if active is not None:
            await asyncio.gather(active, return_exceptions=True)

    server = web.Application(client_max_size=65536, middlewares=[authorize])
    server.router.add_get("/v1/models", models)
    server.router.add_post("/v1/chat/completions", complete)
    server.on_cleanup.append(finish)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--port", type=int, default=18045)
    parser.add_argument(
        "--profile",
        choices=("reopen", "cap512", "direct", "fast"),
        default="reopen",
        help="Select a fixed agent profile for this server.",
    )
    args = parser.parse_args()
    token = os.environ.pop("GLIMMER_REPAIR_TOKEN", "")
    revision, files = repository(args.repo)

    def generate(issue, mode):
        def ask(body, *, prefill=False):
            return quality.generate(proc, log, "repair", body, prefill=prefill)

        return trial(
            {"problem_statement": issue, "files": files},
            mode,
            ask,
        )

    try:
        server = app(revision, generate, token, args.profile)
    except ValueError as exc:
        parser.error(str(exc))
    with suite.session("direct" if args.profile == "direct" else "code6", "repair") as (
        proc,
        log,
    ):
        print(f"Read-only Python snapshot {revision}", flush=True)
        web.run_app(server, host="127.0.0.1", port=args.port, access_log=None)


if __name__ == "__main__":
    main()
