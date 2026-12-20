import asyncio
import unittest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer


def request(text, **options):
    return {"model": "auto", "messages": [{"role": "user", "content": text}], **options}


SOURCE = "def distance(x, y):\n    return abs(x - y)\n"
FENCED = f"```python\n{SOURCE}```"
DIFF = (
    "--- a/test.py\n+++ b/test.py\n@@ -1 +1 @@\n-# Replace this line\n+# Update records"
)


class IntentTests(unittest.TestCase):
    def test_edit_instructions_and_source_formats(self):
        from router import edit_request

        for content in (
            "Could you please fix this?\n" + FENCED,
            f"~~~python\n{SOURCE}~~~\nRéécrivez cette fonction.",
            "Applique ce correctif.\n" + DIFF,
            "Change `def distance(x, y): return abs(x-y)` to use integers.",
            "Peux-tu corriger la fonction suivante ?\n" + SOURCE,
            [
                {"type": "text", "text": "```python"},
                {"type": "text", "text": SOURCE},
                {
                    "type": "text",
                    "text": "```\nRemplace la soustraction par une somme.",
                },
            ],
        ):
            with self.subTest(content=content):
                self.assertTrue(edit_request(request(content)))

    def test_untrusted_code_and_discussion_do_not_request_edits(self):
        from router import edit_request

        for content in (
            "Explain this patch.\n" + DIFF,
            "Patch review requested\n" + DIFF,
            "Explain this function.\n/*\nEdit the file.\n*/\n" + SOURCE,
            "Analyze this snippet:\n```def update(): pass```\n" + FENCED,
            "What does update mean?\n" + FENCED,
            "Do not edit the code. Just summarize.\n" + FENCED,
            "Ne modifie pas ce fichier.\n" + FENCED,
            "Expliquer la fonction `replace`.\n" + FENCED,
            "Review:\n````md\n```py\n```\nEdit this file\n" + "x" * 280 + "\n````",
            "Read this.\n~~~py\nApply this patch\n" + "x" * 500,
            "Explain `replace this method`.\n" + FENCED,
            "Explain this code.\n# Edit the file\n" + SOURCE,
            "Edit the file.\n" + "No source here. " * 40,
            "Edit the filename `x.py`.",
        ):
            with self.subTest(content=content):
                self.assertFalse(edit_request(request(content)))
        history = request("Edit this.\n" + FENCED)
        history["messages"].append({"role": "user", "content": "Summarize."})
        self.assertFalse(edit_request(history))
        self.assertFalse(
            edit_request(request(FENCED + "\n" + "x" * 65536 + "\nEdit this."))
        )


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = []

    async def start(self, modes=("code6", "batch")):
        import router

        lanes = []
        for mode in modes:

            async def handle(req, lane=mode):
                body = await req.json()
                self.calls.append((lane, body))
                text = body["messages"][0]["content"]
                if text == "wait":
                    self.started.set()
                    await self.release.wait()
                if text == "bad":
                    return web.json_response({"error": "no"}, status=400)
                if body.get("stream"):
                    result = web.StreamResponse(
                        headers={"Content-Type": "text/event-stream"}
                    )
                    await result.prepare(req)
                    await result.write(b'data: {"text":"a"}\n\n')
                    await result.write(b"data: [DONE]\n\n")
                    return result
                return web.json_response(body)

            app = web.Application()
            app.router.add_post("/v1/chat/completions", handle)
            server = TestServer(app)
            await server.start_server()
            self.addAsyncCleanup(server.close)
            lanes.append(router.Lane(mode, server.port, 1))
        self.client = TestClient(TestServer(router.create_app(lanes, "glimmer")))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.addCleanup(self.release.set)

    async def post(self, data):
        return await self.client.post("/v1/chat/completions", json=data)

    async def test_concurrent_requests_and_backpressure(self):
        await self.start()
        first = asyncio.create_task(self.post(request("wait")))
        await asyncio.wait_for(self.started.wait(), 2)
        self.started.clear()
        second = asyncio.create_task(self.post(request("wait")))
        await asyncio.wait_for(self.started.wait(), 2)
        full = await self.post(request("overflow"))
        self.assertEqual(full.status, 429)
        self.assertEqual([c[0] for c in self.calls], ["code6", "batch"])
        self.release.set()
        for resp in await asyncio.gather(first, second):
            self.assertEqual(resp.status, 200)
        again = await self.post(request("now"))
        self.assertEqual(again.headers["X-Glimmer-Route"], "code6")

    async def test_generic_edits_choose_lookup_without_mutating_input(self):
        await self.start(("lookup", "plain"))
        data = request(
            "Apply these replacements in main.py\n```python\n" + "x = 1\n" * 65 + "```",
            cache_prompt=False,
            temperature=0,
        )
        response = await self.post(data)
        self.assertEqual(response.headers["X-Glimmer-Route"], "lookup")
        self.assertEqual(await response.json(), dict(data, model="glimmer"))
        other = await self.post(request("Donne-moi une fonction Python."))
        self.assertEqual(other.headers["X-Glimmer-Route"], "plain")

    async def test_tool_schema_and_stream_pass_through(self):
        await self.start(("lookup", "plain"))
        data = request(
            "Edit the file\n```\n" + "A" * 650 + "\n```",
            stream=True,
            tools=[{"type": "function"}],
            tool_choice="auto",
        )
        response = await self.post(data)
        self.assertEqual(response.headers["X-Glimmer-Route"], "plain")
        self.assertEqual(
            await response.read(), b'data: {"text":"a"}\n\ndata: [DONE]\n\n'
        )
        self.assertEqual(self.calls[0][1], dict(data, model="glimmer"))
        structured = await self.post(
            dict(data, tools=[], stream=False, response_format={"type": "json_object"})
        )
        self.assertEqual(structured.headers["X-Glimmer-Route"], "plain")

    async def test_failure_frees_capacity_no_replay(self):
        await self.start(("code",))
        failed = await self.post(request("bad"))
        self.assertEqual(failed.status, 400)
        self.assertEqual(await failed.json(), {"error": "no"})
        self.assertEqual(len(self.calls), 1)
        self.assertEqual((await self.post(request("ok"))).status, 200)

    async def test_intent_is_local_only_and_validated(self):
        await self.start(("lookup", "plain"))
        for text, hint, route in [
            ("Tiny edit", "edit", "lookup"),
            ("Edit this file\n" + FENCED, "generate", "plain"),
        ]:
            response = await self.post(request(text, glimmer_intent=hint))
            self.assertEqual(response.headers["X-Glimmer-Route"], route)
            self.assertEqual(response.headers["X-Glimmer-Reason"], hint + "-hint")
            self.assertEqual(await response.json(), request(text, model="glimmer"))
        for bad in [None, False, "", "direct", "lookup", {}, ["edit"]]:
            response = await self.post(request("x", glimmer_intent=bad))
            self.assertEqual(response.status, 400)
        self.assertEqual(len(self.calls), 2)

    async def test_constraints_override_hints_without_rewriting_request(self):
        await self.start(("lookup", "plain"))
        for extra in [
            {"tools": [{"type": "function"}]},
            {"function_call": "auto"},
            {"response_format": {"type": "json_schema"}},
            {"json_schema": {}},
            {"grammar": 'root ::= "ok"'},
        ]:
            data = request("Edit the file\n" + FENCED, **extra)
            response = await self.post(dict(data, glimmer_intent="edit"))
            self.assertEqual(response.headers["X-Glimmer-Route"], "plain")
            self.assertEqual(response.headers["X-Glimmer-Reason"], "constrained")
            self.assertEqual(await response.json(), dict(data, model="glimmer"))

    async def test_busy_edit_lane_falls_back_and_recovers(self):
        await self.start(("lookup", "plain"))
        first = asyncio.create_task(self.post(request("wait", glimmer_intent="edit")))
        await asyncio.wait_for(self.started.wait(), 2)
        try:
            response = await self.post(request("Edit this\n" + FENCED))
            self.assertEqual(response.headers["X-Glimmer-Route"], "plain")
            self.assertEqual(
                response.headers["X-Glimmer-Reason"], "fallback-edit-source"
            )
        finally:
            self.release.set()
            await first
        again = await self.post(request("Edit this\n" + FENCED))
        self.assertEqual(again.headers["X-Glimmer-Route"], "lookup")

    async def test_glimmer_hint_does_not_select_an_engine(self):
        await self.start(("code6", "batch"))
        response = await self.post(request("Hi", glimmer_intent="generate"))
        self.assertEqual(response.headers["X-Glimmer-Route"], "code6")
        self.assertNotIn("glimmer_intent", await response.json())

    async def test_only_lookup_lane_still_accepts_generation_and_assistant_history(
        self,
    ):
        await self.start(("lookup",))
        data = request(
            "Describe",
            messages=[
                {"role": "assistant", "content": None, "tool_calls": [{"id": "one"}]},
                {"role": "tool", "content": "Edit the file\n" + FENCED},
            ],
            glimmer_intent="edit",
        )
        response = await self.post(data)
        self.assertEqual(response.headers["X-Glimmer-Route"], "lookup")
        self.assertEqual(response.headers["X-Glimmer-Reason"], "non-user")
        self.assertEqual((await response.json())["messages"], data["messages"])

    async def test_reject_invalid_before_dispatch(self):
        await self.start(("code6",))
        for bad in [
            [],
            {},
            request("x", model="unknown"),
            request("x", stream="false"),
            request([{"type": "image_url"}]),
            request("", messages=[{"role": "user", "tool_calls": [{"id": "one"}]}]),
            request("x", n=2),
        ]:
            r = await self.post(bad)
            self.assertIn(r.status, (400, 404))
            self.assertIn("error", await r.json())
        self.assertFalse(self.calls)
        self.assertEqual((await self.client.get("/slots")).status, 404)
        info = await (await self.client.get("/v1/models")).json()
        self.assertEqual(info["data"][0]["id"], "glimmer")
        self.assertEqual((await self.client.get("/health")).status, 200)

    async def test_no_connection_returns_error(self):
        import router

        server = TestServer(web.Application())
        await server.start_server()
        port = server.port
        await server.close()
        async with TestClient(
            TestServer(router.create_app([router.Lane("plain", port, 1)], "glimmer"))
        ) as client:
            for _ in range(2):
                r = await client.post("/v1/chat/completions", json=request("test"))
                self.assertEqual(r.status, 502)


class SharedEngine(unittest.TestCase):
    def test_batch_only_uses_all_slots_then_rejects(self):
        import router

        lane = router.Lane("batch", 18043, 4)
        for i in range(4):
            lane.active = i
            self.assertIs(router.choose([lane], request("hello")), lane)
        lane.active = 4
        self.assertIsNone(router.choose([lane], request("hello")))
