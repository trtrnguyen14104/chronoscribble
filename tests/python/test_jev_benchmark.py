import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web

from apps.local.model_settings import ModelSettings
from tools.benchmark_jev import CLASSIFIERS, GOLD, run, score, simulated_reply


class JevBenchmarkTests(unittest.IsolatedAsyncioTestCase):
    async def test_benchmark_uses_same_source_and_keeps_arms_isolated(self):
        cases = json.loads(GOLD.read_bytes())
        transport = AsyncMock(side_effect=AssertionError("The simulated benchmark attempted a provider call."))
        with patch.object(ModelSettings, "provider_request", transport):
            report = await run(cases)
        transport.assert_not_awaited()
        self.assertEqual(report["mode"], "simulated")
        rows = {(row["case"], row["arm"], row["order"]): row for row in report["runs"]}
        self.assertEqual(len(rows), len(cases) * 5)
        self.assertTrue(all(row["state"] == "succeeded" and row["complete"] for row in rows.values()))
        for case in cases:
            with self.subTest(case=case["id"]):
                off = rows[case["id"], "off", "original"]
                suggestion = rows[case["id"], "suggestion", "original"]
                hint = rows[case["id"], "hint", "original"]
                self.assertEqual({row["sourceRevisionId"] for row in (off, suggestion, hint)}, {off["sourceRevisionId"]})
                self.assertEqual({part["chunkId"] for row in (off, suggestion, hint)
                                  for part in row["draftChunks"]}, {off["draftChunks"][0]["chunkId"]})
                self.assertTrue(all(call["operation"] in ("extract", "repair") for call in off["calls"]))
                self.assertEqual(suggestion["suggestedTopic"], case["topic"])
                self.assertEqual(hint["suggestedTopic"], case["topic"])
                for row, expected in ((off, None), (suggestion, None), (hint, case["topic"])):
                    self.assertEqual(
                        {call["topicHint"] for call in row["calls"] if call["operation"] in ("extract", "repair")},
                        {expected},
                    )
                reversed_ = rows[case["id"], "hint", "reversed"]
                self.assertEqual(reversed_["calls"][0]["options"], list(reversed(hint["calls"][0]["options"])))
        self.assertEqual(report["summary"]["hint"]["fallbacks"], 2)
        self.assertEqual(report["summary"]["hint"]["calls"]["repair"]["requests"], 1)
        self.assertEqual(report["summary"]["hint"]["orderCheckCalls"]["repair"]["requests"], 1)
        self.assertEqual(report["summary"]["hint"]["calls"]["jev"]["inputTokensUnreported"], 1)
        self.assertIsNone(report["summary"]["hint"]["calls"]["jev"]["reportedCost"])
        self.assertEqual(report["hintPairs"]["hintAppliedWithSameResolvedTopic"], 8)
        self.assertTrue(report["samePrimarySchemaSupport"])
        self.assertNotIn("benchmark-fixture", json.dumps(report))

    async def test_live_branch_uses_the_http_adapters_with_loopback_fixture(self):
        case = json.loads(GOLD.read_bytes())[0]
        received = []

        async def respond(request):
            body = await request.json()
            received.append((request.path, request.headers.get("Authorization"), body["model"]))
            return web.json_response(simulated_reply(body, case))

        provider = web.Application()
        provider.router.add_post("/v1/chat/completions", respond)
        provider.router.add_post("/v1/systemone", respond)
        runner = web.AppRunner(provider)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            base = f"http://127.0.0.1:{runner.addresses[0][1]}/v1"
            config = {key: value for key, value in os.environ.items() if not key.startswith("CHRONOSCRIBBLE_BENCH_")}
            config.update(CHRONOSCRIBBLE_BENCH_PRIMARY_URL=base, CHRONOSCRIBBLE_BENCH_PRIMARY_MODEL="fixture-chat",
                          CHRONOSCRIBBLE_BENCH_JEV_MODEL="jev-1.0.0", CHRONOSCRIBBLE_BENCH_JEV_KEY="live-path-fixture")
            with (patch.dict(os.environ, config, clear=True),
                  patch.dict(CLASSIFIERS, {"typesafe": base + "/systemone"})):
                result = await run([case], live=True)
            self.assertEqual(len(result["runs"]), 5)
            self.assertTrue(all(row["complete"] for row in result["runs"]))
            self.assertEqual(received.count(("/v1/systemone", "Bearer live-path-fixture", "jev-1.0.0")), 5)
            self.assertEqual(received.count(("/v1/chat/completions", None, "fixture-chat")), 7)
            self.assertNotIn("live-path-fixture", json.dumps(result))
        finally:
            await runner.cleanup()

    def test_reversed_relation_is_counted_as_a_miss(self):
        case = {"concepts": [["MQTT"], ["broker", "message broker"]],
                "relations": [["MQTT", "uses", "broker", "MQTT uses a broker."]]}
        draft = {"chunks": [{
            "output": {
                "nodes": [
                    {"localId": "mqtt", "name": "MQTT"},
                    {"localId": "broker", "name": "Message broker"},
                ],
                "relations": [{"fromLocalId": "broker", "toLocalId": "mqtt", "type": "uses", "origin": "stated"}],
            },
        }]}
        result = score(case, draft)
        self.assertEqual(result["concepts"], {"matched": 2, "predicted": 2, "expected": 2})
        self.assertEqual(result["relations"], {"matched": 0, "predicted": 1, "expected": 1})
        self.assertEqual(result["reversedRelations"], 1)
