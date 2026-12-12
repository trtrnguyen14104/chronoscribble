import json
import os
import unittest
from unittest.mock import patch

from aiohttp import web

from apps.local.contracts import AppError
from tools.benchmark_jev import CLASSIFIERS
from tools.benchmark_jev_review import GOLD, evaluate, evaluate_live


class JevReviewBenchmarkTests(unittest.IsolatedAsyncioTestCase):
    async def test_synthetic_report_distinguishes_anchoring_and_support(self):
        cases = json.loads(GOLD.read_bytes())
        report = await evaluate(cases)
        summary = report["summary"]
        self.assertEqual((summary["scored"], summary["blockedAnchors"]), (12, 2))
        self.assertEqual(summary["calls"]["jev"]["requests"], 12)
        self.assertEqual(summary["thresholds"][1]["unsupportedFlagged"], 5)
        self.assertEqual(summary["thresholds"][2]["unsupportedFlagged"], 6)
        self.assertEqual(summary["thresholds"][2]["supportedFlagged"], 1)
        rows = {row["id"]: row for row in report["cases"]}
        for name in ("fabricated-en", "ambiguous-vi"):
            self.assertNotIn("call", rows[name])
            self.assertNotIn("state", rows[name])
        self.assertEqual(rows["unquoted-en"]["state"]["quotations"], ["The broker handles subscriptions."])
        self.assertEqual(rows["normalized-en"]["state"]["quotations"], [
            "SQLite   uses a write-ahead log in WAL mode.",
        ])
        self.assertEqual(len(rows["multi-quote-vi"]["state"]["quotations"]), 2)

    async def test_invalid_answers_and_provider_failure_are_unscored(self):
        cases = json.loads(GOLD.read_bytes())
        cases = [case for case in cases if case["supported"] is False]
        replies = iter([
            {"type": "choice", "noul": 0.1},
            {"type": "noul", "noul": True},
            {"type": "noul", "noul": -0.1},
            {"type": "noul", "noul": float("nan")},
            {},
            AppError(503, "MODEL_PROVIDER_BUSY", "Fixture overload."),
        ])

        async def send(_):
            reply = next(replies)
            if isinstance(reply, AppError):
                raise reply
            return {"answers": {"supports_claim": reply}}

        result = await evaluate(cases, send)
        self.assertEqual(result["summary"]["scored"], 0)
        self.assertEqual(result["summary"]["unsupportedUnscored"], 6)
        self.assertEqual(result["summary"]["thresholds"][1]["unsupportedScoredWithoutFlag"], 0)
        self.assertEqual(result["cases"][-1]["error"], "MODEL_PROVIDER_BUSY")
        self.assertTrue(all(row["supportProbability"] is None for row in result["cases"]))

    async def test_live_path_sends_only_the_selected_quote_and_relationship(self):
        cases = json.loads(GOLD.read_bytes())
        chosen = [case for case in cases if case["id"] in ("unquoted-en", "fabricated-en", "ambiguous-vi")]
        received = []

        async def respond(request):
            received.append((request.headers.get("Authorization"), await request.json()))
            return web.json_response({
                "model": "jev-1.0.0",
                "answers": {"supports_claim": {"type": "noul", "noul": 0.1}},
                "usage": {"input_tokens": 34, "output_tokens": 6},
            })

        app = web.Application()
        app.router.add_post("/v1/systemone", respond)
        runner = web.AppRunner(app)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            endpoint = f"http://127.0.0.1:{runner.addresses[0][1]}/v1/systemone"
            with (patch.dict(os.environ, {"CHRONOSCRIBBLE_BENCH_JEV_MODEL": "jev-1.0.0",
                                          "CHRONOSCRIBBLE_BENCH_JEV_KEY": "review-test-fixture"}),
                  patch.dict(CLASSIFIERS, {"typesafe": endpoint})):
                result = await evaluate_live(chosen)
            self.assertEqual(result["summary"]["calls"]["jev"]["inputTokens"], 34)
            self.assertEqual(len(received), 1)
            key, request = received[0]
            self.assertEqual(key, "Bearer review-test-fixture")
            self.assertEqual(request["model"], "jev-1.0.0")
            self.assertEqual(request["questions"]["supports_claim"]["type"], "noul")
            self.assertEqual(request["state"], {
                "relationship": chosen[0]["claim"], "quotations": ["The broker handles subscriptions."],
            })
            self.assertNotIn("review-test-fixture", json.dumps(result))
        finally:
            await runner.cleanup()
