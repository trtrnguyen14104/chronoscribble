import asyncio
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import ClientSession

from apps.local.contracts import AppError
from apps.local.semantic_analysis import SemanticAnalysis, decide, writing_batches
from apps.local.server import serve
from test_analysis import add_source, consent, provider, wait_for_job
from test_local_backend import authenticate, request
from test_semantic_contracts import check_trace


def ideas(count):
    return [{"id": f"u{i}", "role": "idea", "excerpts": [{"text": "The review starts in 10 days."}]}
            for i in range(count)]


def note(key, title="Review"):
    return {"id": key, "title": title, "summary": "The review starts in 10 days.", "markdown": ""}


class SemanticBudgetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        models = SimpleNamespace(output_tokens=lambda: 8192)
        extraction = SimpleNamespace(store=None, app=SimpleNamespace(models=models))
        self.client = SemanticAnalysis(extraction, {"notebook_id": "n"}, {"semanticEngine": "jev"})

    def test_input_and_output_boundaries(self):
        self.assertEqual([len(b) for b in writing_batches(ideas(63), 8192)], [16, 16, 16, 15])
        self.assertEqual([len(b) for b in writing_batches(ideas(5), 1024)], [2, 2, 1])
        large = ideas(4)
        for idea in large:
            idea["excerpts"] = [{"text": "a" * 600, "context": "b" * 160}] * 8
        self.assertEqual([len(b) for b in writing_batches(large, 8192)], [2, 2])

    async def test_only_repair_missing_duplicate_and_unsupported_once(self):
        calls = []

        async def write(_, payload):
            calls.append([item["id"] for item in payload["ideas"]])
            if len(calls) == 1:
                return {"notes": [note("u0"), note("u1"), note("u1"), note("u2", "99 days"), note("bogus")]}
            return {"notes": [note("u1"), note("u2"), note("u3", " ")]}

        self.client.model = write
        saved = {"u4": note("u4")}
        error = await self.client.write(ideas(5), "en", saved, lambda _: None)
        self.assertEqual(error, "COVERAGE_INCOMPLETE")
        self.assertEqual(calls, [["u0", "u1", "u2", "u3"], ["u1", "u2", "u3"]])
        self.assertEqual(set(saved), {"u0", "u1", "u2", "u4"})

    async def test_quota_drains_sibling_preserves_success_and_stops_next_window(self):
        calls = []
        progress = []

        async def write(_, payload):
            calls.append(payload["ideas"][0]["id"])
            if len(calls) == 1:
                raise AppError(429, "MODEL_QUOTA", "quota")
            return {"notes": [note(item["id"]) for item in payload["ideas"]]}

        self.client.model = write
        saved = {}
        error = await self.client.write(ideas(40), "en", saved, lambda _: None, parallelism=2,
                                        progress=lambda *args: progress.append(args))
        self.assertEqual(calls, ["u0", "u16"])
        self.assertEqual(error, "MODEL_QUOTA")
        self.assertEqual(len(saved), 16)
        self.assertEqual(progress[-1], ("writing", 16, 40))

    async def test_parallel_decisions_equal_serial_and_stop_on_revocation(self):
        units = [{**idea, "text": "Test", "context": ""} for idea in ideas(80)]
        pairs = [(i, i + 1) for i in range(len(units) - 1)]
        active = peak = 0

        async def ask(_, questions):
            nonlocal active, peak
            active += 1
            peak = max(active, peak)
            await asyncio.sleep(0)
            active -= 1
            choices = dict(content="content", boundary="same_topic", identity="different_idea", relation="no_relation")
            return {key: {"choice": choices[key.split(":")[0]],
                          "probabilities": {label: int(label == choices[key.split(":")[0]])
                                            for label in question["criteria"]}}
                    for key, question in questions.items()}

        serial = await decide(units, pairs, {}, "jev", ask, embedded=False)
        concurrent = await decide(units, pairs, {}, "jev", ask, embedded=False, parallelism=3)
        self.assertEqual(peak, 3)
        self.assertEqual(serial, concurrent)

        async def revoked(*_):
            raise AppError(409, "MODEL_CONSENT_REVOKED", "revoked")

        with self.assertRaises(AppError):
            await decide(units, pairs, {}, "jev", revoked, embedded=False, parallelism=3)

    async def test_truncation_publishes_only_source_drafts_and_retry_replaces_them(self):
        seen = []

        async def respond(body):
            if body["task"] == "semantic_decisions":
                return {"answers": [{"id": key, "choice": "content"} for key in body["questions"]]}
            seen.extend(body["ideas"])
            return {"notes": [dict(note(item["id"]), summary="=") for item in body["ideas"]]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(respond, usage={"prompt_tokens": 44, "completion_tokens": 7}) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                book, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                        headers=auth, json={"name": "Drafts"})
                prefix = f"/notebooks/{book['id']}"
                text = "The review starts in 10 days."
                source = await add_source(client, app, auth, prefix, text)
                await consent(client, app, auth, endpoint)
                url = f"{prefix}/sources/{source['id']}/analysis"
                original = SemanticAnalysis.model

                async def truncate(instance, task, payload):
                    if task == "writing":
                        raise AppError(502, "MODEL_OUTPUT_TRUNCATED", "truncated")
                    return await original(instance, task, payload)

                with patch.object(SemanticAnalysis, "model", truncate):
                    job, _ = await request(client, app, "POST", prefix + "/extractions", expected=202, headers=auth,
                                           json={"sourceIds": [source["id"]], "outputLang": "auto", "allowInferred": False})
                    await wait_for_job(client, app, auth, job["id"])
                status, _ = await request(client, app, "GET", url, headers=auth)
                self.assertTrue(status["sourceDrafts"])
                self.assertEqual(status["publishedNotes"], 1)
                self.assertEqual(status["missing"][0]["code"], "MODEL_OUTPUT_TRUNCATED")
                trace = check_trace(app.store, source["activeRevisionId"])
                self.assertTrue(trace["publication"]["sourceDrafts"])
                self.assertNotIn(text, json.dumps(trace))
                retry, _ = await request(client, app, "POST", url + "/retry", headers=auth, expected=202, json={})
                await wait_for_job(client, app, auth, retry["id"])
                final, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(final["missing"], [])
                self.assertTrue(seen[0]["copySummary"])
                recovered = check_trace(app.store, source["activeRevisionId"])
                self.assertFalse(recovered["publication"]["sourceDrafts"])
                self.assertEqual(recovered["answers"], trace["answers"])
                self.assertEqual(final["usage"], {"requests": 1, "inputTokens": 44, "outputTokens": 7, "unreported": 0})
                self.assertEqual([tuple(row) for row in app.store.all("SELECT name,summary FROM concept_contents")],
                                 [("Review", text)])
                result = json.loads(app.store.one("SELECT result_json FROM jobs WHERE id=?", retry["id"])[0])
                self.assertTrue(result["complete"])
                self.assertEqual(set(result["timings"]), {"prepareMs", "decideMs", "writeMs"})
