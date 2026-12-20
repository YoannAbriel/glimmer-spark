import asyncio
import unittest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer


def request(text, **options):
    return {"model": "auto", "messages": [{"role": "user", "content": text}], **options}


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

    async def test_reject_invalid_before_dispatch(self):
        await self.start(("code6",))
        for bad in [
            [],
            {},
            request("x", model="unknown"),
            request("x", stream="false"),
            request([{"type": "image_url"}]),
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
