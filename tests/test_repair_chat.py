import asyncio
import json
import threading
import unittest

from aiohttp.test_utils import TestClient, TestServer

from evaluation.explore import chat

TOKEN = "a" * 48
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PATH = "/v1/chat/completions"
BODY = {
    "model": "glimmer-repair",
    "messages": [{"role": "user", "content": "Fix add()"}],
    "temperature": 0,
}
PATCH = "--- a/math.py\n+++ b/math.py\n@@ -1 +1 @@\n-return a-b\n+return a+b\n"


class RepairChatTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.started = threading.Event()
        self.gate = threading.Event()
        self.gate.set()

        def generate(issue, mode):
            self.calls.append(issue)
            self.started.set()
            self.gate.wait(3)
            if issue == "busy":
                raise SystemExit("private backend message")
            return {
                "diff": PATCH if issue != "fail" else "",
                "route": "direct",
                "calls": [{"prefill": True}, {}],
                "elapsed": 1.25,
            }

        self.client = TestClient(TestServer(chat.app("abcdef", generate, TOKEN)))
        await self.client.start_server()

    async def asyncTearDown(self):
        self.gate.set()
        await self.client.close()

    async def request(self, **data):
        return await self.client.post(PATH, json={**BODY, **data}, headers=AUTH)

    async def test_auth_and_scope(self):
        with self.assertRaises(ValueError):
            chat.app("a", None, "")
        self.assertEqual((await self.client.get("/v1/models")).status, 401)
        self.assertEqual((await self.client.post(PATH, json=BODY)).status, 401)
        for kwargs in (
            {"repo": "elsewhere"},
            {"tools": []},
            {"temperature": 1},
            {"model": "other"},
            {"messages": BODY["messages"] * 2},
            {"messages": [{"role": "system", "content": "hi"}]},
            {"messages": [{"role": "user", "content": "x" * 8001}]},
            {"stream": 1},
        ):
            self.assertEqual((await self.request(**kwargs)).status, 400)
        self.assertEqual(self.calls, [])

    async def test_response_and_buffered_events(self):
        models = await (await self.client.get("/v1/models", headers=AUTH)).json()
        self.assertEqual(models["data"][0]["id"], BODY["model"])
        response = await (await self.request()).json()
        self.assertEqual(response["choices"][0]["message"]["content"], PATCH)
        self.assertEqual(response["repair"]["calls"], ["direct", "fast"])
        self.assertEqual(response["repair"]["revision"], "abcdef")
        self.assertFalse(response["repair"]["tested"])
        stream = await self.request(stream=True)
        self.assertEqual(stream.content_type, "text/event-stream")
        self.assertTrue((await stream.text()).endswith("data: [DONE]\n\n"))
        self.assertEqual(self.calls, ["Fix add()"] * 2)

    async def test_no_patch_and_guard_are_errors(self):
        for issue, status in [("fail", 422), ("busy", 503)]:
            response = await self.request(messages=[{"role": "user", "content": issue}])
            self.assertEqual(response.status, status)
            self.assertNotIn("private", await response.text())
        self.assertEqual((await self.request()).status, 200)

    async def test_busy(self):
        self.gate.clear()
        first = asyncio.create_task(self.request())
        self.assertTrue(await asyncio.to_thread(self.started.wait, 2))
        self.assertEqual((await self.request()).status, 429)
        self.gate.set()
        self.assertEqual((await first).status, 200)
        self.assertEqual(len(self.calls), 1)

    async def test_direct_server_without_prefill_reports_direct(self):
        result = {"diff": PATCH, "calls": [{}, {}], "elapsed": 2}
        response = chat.response(result, "abc", False, "direct")
        meta = json.loads(response.text)["repair"]
        self.assertEqual(meta["profile"], "direct")
        self.assertEqual(meta["route"], "direct")
        self.assertEqual(meta["calls"], ["direct", "direct"])

    async def test_disconnected_client_keeps_slot(self):
        self.gate.clear()
        first = asyncio.create_task(self.request())
        try:
            self.assertTrue(await asyncio.to_thread(self.started.wait, 2))
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            self.assertEqual((await self.request()).status, 429)
            self.assertEqual(len(self.calls), 1)
        finally:
            self.gate.set()

    async def test_manual_reasoning_retry_shares_one_engine(self):
        modes = []

        def generate(issue, mode):
            modes.append(mode)
            return {"diff": PATCH, "elapsed": 1, "calls": [{}]}

        for profile in ["cap512", "reopen", "direct", "fast"]:
            async with TestClient(
                TestServer(chat.app("a", generate, TOKEN, profile))
            ) as client:
                models = await (await client.get("/v1/models", headers=AUTH)).json()
                ids = [entry["id"] for entry in models["data"]]
                supported = profile in {"cap512", "reopen"}
                self.assertEqual("glimmer-repair-reason" in ids, supported)
                retry = await client.post(
                    PATH, json=dict(BODY, model="glimmer-repair-reason"), headers=AUTH
                )
                if supported:
                    answer = await retry.json()
                    self.assertEqual(answer["model"], "glimmer-repair-reason")
                    self.assertEqual(answer["repair"]["profile"], "fast")
                else:
                    self.assertEqual(retry.status, 400)
        self.assertEqual(modes, ["fast", "fast"])

    async def test_checked_profile_tests_retry_before_returning_it(self):
        def generate(issue, mode):
            return {
                "diff": PATCH.replace("a+b", "a*b") if mode == "quick" else PATCH,
                "calls": [{"prefill": mode == "quick"}],
                "elapsed": 1,
            }

        server = chat.app(
            "abc", generate, TOKEN, "checked", check=lambda diff: "+return a+b" in diff
        )
        async with TestClient(TestServer(server)) as client:
            reply = await client.post(PATH, json=BODY, headers=AUTH)
            self.assertEqual(reply.status, 200)
            data = await reply.json()
            self.assertEqual(data["choices"][0]["message"]["content"], PATCH)
            self.assertEqual(data["repair"]["checks"], ["fail", "pass"])
            self.assertEqual(data["repair"]["calls"], ["direct", "fast"])
            self.assertTrue(data["repair"]["tested"])
            self.assertFalse(data["repair"]["applied"])
            bypass = await client.post(
                PATH, json=dict(BODY, model="glimmer-repair-reason"), headers=AUTH
            )
            self.assertEqual(bypass.status, 400)

    async def test_checked_never_serves_unverified_code(self):
        def generate(issue, mode):
            return {"diff": PATCH, "calls": [{}], "elapsed": 1}

        with self.assertRaises(ValueError):
            chat.app("abc", generate, TOKEN, "checked")
        for verdict, expected in [(False, 422), (None, 503)]:
            server = chat.app(
                "abc", generate, TOKEN, "checked", check=lambda diff, v=verdict: v
            )
            async with TestClient(TestServer(server)) as client:
                reply = await client.post(PATH, json=BODY, headers=AUTH)
                self.assertEqual(reply.status, expected)
                self.assertNotIn("return a+b", await reply.text())

    async def test_reselect_only_for_missing_quick_patch(self):
        def generate(issue, mode):
            return {
                "diff": PATCH if mode == "reselect" else "",
                "calls": [{}],
                "elapsed": 1,
            }

        server = chat.app("abc", generate, TOKEN, "checked", check=bool, reselect=True)
        async with TestClient(TestServer(server)) as client:
            reply = await client.post(PATH, json=BODY, headers=AUTH)
            self.assertEqual(reply.status, 200)
            meta = (await reply.json())["repair"]
            self.assertEqual(meta["checks"], ["empty", "pass"])
            self.assertEqual(meta["attempts"], ["quick", "reselect"])
