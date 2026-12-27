import json
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import ClientSession, web

from apps.local import decision_policy as policy, semantic_decisions as decisions, semantic_units
from apps.local.contracts import AppError, compact
from apps.local.semantic_analysis import (
    DECISION_INPUT_BYTES, SemanticAnalysis, decide, resolve, supported_note, writing_batches,
)
from provider_fixture import serve
from test_analysis import add_source, analyze, consent, provider, wait_for_job
from test_local_backend import authenticate, request
from test_semantic_contracts import check_trace


def choice(question, label, score=1):
    others = len(question["criteria"]) - 1
    return {"choice": label, "probabilities": {
        key: score if key == label else (1 - score) / others for key in question["criteria"]}}


def options(endpoint):
    return {"useJev": True, "jevKey": "fixture", "classifierConnection": {
        "preset": "custom", "baseUrl": endpoint, "path": "/systemone", "model": "fixture-jev"}}


class DecisionPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_targeted_repair_separates_abstention_and_bad_answers(self):
        questions = dict(decisions.question("identity", "a", key) for key in "bcdef")
        good, omitted, malformed, unsure, weak = questions
        calls = []

        async def ask(_, pending):
            calls.append(list(pending))
            if len(calls) > 1:
                return {malformed: None}
            return {good: choice(pending[good], "same_idea"), malformed: {"choice": "same_idea"},
                    unsure: choice(pending[unsure], "uncertain"),
                    weak: choice(pending[weak], "different_idea", .4)}

        records, error = await resolve("jev", ask, lambda _: {}, questions)
        self.assertIsNone(error)
        self.assertEqual(calls, [list(questions), [omitted, malformed]])
        self.assertEqual([records[key]["status"] for key in questions],
                         ["accepted", "missing", "invalid", "uncertain", "low_confidence"])
        self.assertEqual(policy.accepted(records[weak]), "uncertain")
        self.assertEqual(records[weak]["probabilities"]["different_idea"], .4)

    async def test_stronger_parent_wins_and_uncertainty_never_joins_sections(self):
        units = [{"id": key, "text": key, "context": ""} for key in "abc"]
        scores = {(0, 1): .96, (0, 2): .82}

        async def ask(_, questions):
            labels = dict(boundary="uncertain", content="content", identity="different_idea", relation="no_relation")
            return {key: choice(question, "part_of_forward" if key.endswith(":part_of") else labels[key.split(":")[0]],
                                .81 if key == "relation:a:b:part_of" else .99)
                    for key, question in questions.items()}

        result = await decide(units, list(scores), scores, "jev", ask, embedded=False)
        self.assertEqual(result["edges"], [("a", "c", "part_of")])
        self.assertEqual(result["sections"], {})
        self.assertEqual(result["gaps"], [])

    def test_qualifiers_in_claims_and_translations(self):
        for text, unsupported, supported in (
            ("Thuốc này không an toàn.", "Thuốc này an toàn.", "This drug is not safe."),
            ("The path is open.", "The path is not open.", "Đường đang mở."),
            ("Only if approved, release the build.", "Release the build.", "Chỉ khi được duyệt mới phát hành."),
            ("Chi phí có thể tăng.", "Chi phí tăng.", "Costs may rise."),
            ("A causes B.", "B causes A.", "A gây ra B."),
            ("TS. An chưa tới.", "TS. An đã tới.", "TS. An chưa tới."),
        ):
            subject = {"excerpts": [{"text": text}]}
            with self.subTest(text=text):
                self.assertFalse(supported_note(subject, dict(title="Test", summary=unsupported, markdown="")))
                self.assertFalse(supported_note(subject, dict(title="Test", summary=text, markdown=unsupported)))
                self.assertTrue(supported_note(subject, dict(title="Test", summary=supported, markdown="")))

    async def test_single_oversized_subject_and_large_question_windows(self):
        huge = {"id": "g", "role": "group", "excerpts": [{"text": "a" * 600}] * 40}
        with self.assertRaises(AppError):
            list(writing_batches([huge], 8192))
        small = {"id": "u", "role": "idea", "excerpts": [{"text": "Test."}]}
        models = SimpleNamespace(output_tokens=lambda: 8192)
        client = SemanticAnalysis(SimpleNamespace(store=None, app=SimpleNamespace(models=models)),
                                  {"notebook_id": "n"}, {"semanticEngine": "jev"})
        client.model = AsyncMock(return_value={"notes": [
            {"id": "u", "title": "Test", "summary": "Test.", "markdown": ""}]})
        saved = {}
        error = await client.write([huge, small], "en", saved, lambda _: None)
        self.assertEqual(error, "MODEL_REQUEST_REJECTED")
        self.assertEqual(list(saved), ["u"])
        self.assertEqual(client.model.await_args.args[1]["ideas"], [small])
        units = [{"id": str(i), "text": "ế" * 600, "context": "x" * 160} for i in range(48)]
        sizes = []

        async def ask(state, questions):
            sizes.append(len(compact({"state": state, "questions": questions}).encode()))
            return {key: choice(question, "uncertain") for key, question in questions.items()}

        await decide(units, [], {}, "jev", ask, embedded=False)
        self.assertGreater(len(sizes), 4)
        self.assertLessEqual(max(sizes), DECISION_INPUT_BYTES)

    async def test_retry_respects_retry_after_and_stops_on_quota(self):
        client = SemanticAnalysis(SimpleNamespace(store=None), {"notebook_id": "n"}, {"semanticEngine": "jev"})
        client.heartbeat = lambda: {"timeout_seconds": 90}
        rate = AppError(429, "MODEL_RATE_LIMIT", "Retry later")
        rate.retry_after = 7
        send = AsyncMock(side_effect=[rate, AppError(503, "MODEL_PROVIDER_BUSY", "Busy"), "ok"])
        with patch("apps.local.semantic_analysis.asyncio.sleep") as sleep:
            self.assertEqual(await client.request(send), "ok")
            self.assertEqual([call.args[0] for call in sleep.await_args_list], [7, 4])
            quota = AsyncMock(side_effect=AppError(429, "MODEL_QUOTA", "Quota"))
            with self.assertRaises(AppError):
                await client.request(quota)
            self.assertEqual(quota.await_count, 1)

    def test_lexical_candidates_include_late_matches(self):
        units = [{"text": "shared token"} for _ in range(60)]
        self.assertIn((55, 59), semantic_units.candidates(units)[0])

    def test_topic_pages_do_not_drop_later_sources_or_topics(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE topics(id TEXT,status TEXT);
            CREATE TABLE topic_sources(notebook_id TEXT,topic_id TEXT,source_id TEXT);
            CREATE TABLE semantic_sources(source_id TEXT,revision_id TEXT,nodes_json TEXT);
            CREATE TABLE sources(id TEXT,status TEXT,active_revision_id TEXT);
            CREATE TABLE source_texts(revision_id TEXT,text TEXT);
            INSERT INTO topics VALUES ('a','active'),('b','active');
            INSERT INTO topic_sources VALUES ('n','a','own'),('n','b','own');
        """)
        for number in range(66):
            key = f"s{number:03}"
            db.execute("INSERT INTO topic_sources VALUES ('n',?,?)", ("a" if number < 65 else "b", key))
            node = {"id": key, "kind": "idea", "ranges": [[0, 4]]}
            db.execute("INSERT INTO semantic_sources VALUES (?,?,?)", (key, key, compact({"idea": node})))
            db.execute("INSERT INTO sources VALUES (?,'ready',?)", (key, key))
            db.execute("INSERT INTO source_texts VALUES (?,'text')", (key,))
        store = SimpleNamespace(all=lambda sql, *args: db.execute(sql, args).fetchall())
        client = SemanticAnalysis(SimpleNamespace(store=store), {"notebook_id": "n"},
                                  {"semanticEngine": "jev", "sourceId": "own"})
        pages = list(client.topic_pages())
        self.assertEqual([(topic, len(items)) for topic, items in pages], [("a", 64), ("a", 1), ("b", 1)])
        self.assertEqual([key for _, items in pages for key in items], [f"s{i:03}" for i in range(66)])

    async def test_only_missing_relation_leaves_gap_and_keeps_other_decisions(self):
        units = [{"id": key, "text": key, "context": ""} for key in "ab"]
        calls = []

        async def ask(_, questions):
            calls.append(list(questions))
            return {key: "content" if key.startswith("content:") else "different_idea"
                    for key in questions if not key.startswith("relation:")}

        result = await decide(units, [(0, 1)], {}, "llm", ask, embedded=False)
        self.assertEqual(result["gaps"], ["relation"])
        self.assertEqual(result["groups"], {"a": ["a"], "b": ["b"]})
        self.assertEqual(result["edges"], [])
        expected = [f"relation:a:b:{kind}" for kind in decisions.RELATION_KINDS]
        self.assertEqual(calls[-2:], [expected, expected])


class SemanticHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_probe_cannot_grant_access_or_leave_jev_active(self):
        healthy = False

        async def classify(_):
            return web.json_response({"answers": {"check": {"noul": 1}} if healthy else {}})

        with tempfile.TemporaryDirectory() as root:
            async with provider(None, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                path = "/settings/model"
                settings = app.models.settings()
                fixture = {"provider": "openai_compatible", "model": "fixture", "preset": "custom",
                           "baseUrl": endpoint, "allowInsecure": False, "autoAnalyze": False, **options(endpoint)}
                saved, _ = await request(client, app, "PATCH", path, json=fixture,
                                        headers={**auth, "If-Match": f'"{settings["revision"]}"'})
                headers = {**auth, "If-Match": f'"{saved["revision"]}"'}
                activation = path + "/test?automaticImports=on"
                probe, _ = await request(client, app, "POST", activation, headers=headers)
                self.assertEqual(probe["classifierError"], "MODEL_OUTPUT_INVALID")
                self.assertFalse(app.models.settings()["verified"])
                self.assertFalse(app.models.settings()["autoAnalyze"])
                self.assertFalse(app.models.import_automation()["enabled"])
                self.assertIsNone(app.extraction.connection())
                fixture.pop("jevKey")
                denial, _ = await request(client, app, "PATCH", path, headers=headers, expected=409,
                                          json={**fixture, "autoAnalyze": True})
                self.assertEqual(denial["code"], "MODEL_TEST_REQUIRED")
                healthy = True
                await request(client, app, "POST", activation, headers=headers)
                self.assertIsNotNone(app.extraction.connection())
                healthy = False
                await request(client, app, "POST", path + "/test", headers=auth)
                self.assertIsNone(app.extraction.connection())
                self.assertFalse(app.models.settings()["autoAnalyze"])

    async def test_partial_default_run_preserves_evidence_and_invalidates_changed_policy(self):
        calls, writes = [], []
        healthy = False

        async def classify(call):
            questions = (await call.json())["questions"]
            if "check" in questions:
                return web.json_response({"answers": {"check": {"noul": 1}}})
            task = next(iter(questions)).split(":")[0]
            calls.append(task)
            labels = dict(content="content", boundary="new_topic", identity="different_idea", relation="no_relation")
            return web.json_response({"answers": {key: {**choice(q, labels[task]), "confidence": .13}
                                                   for key, q in questions.items()
                                                   if task == "content" or healthy}})

        async def write(body):
            writes.append(body["task"])
            return {"notes": [{"id": item["id"], "title": "Test", "summary": item["excerpts"][0]["text"],
                               "markdown": ""} for item in body["ideas"]]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(write, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                book, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                        headers=auth, json={"name": "Review"})
                prefix = f"/notebooks/{book['id']}"
                source = await add_source(client, app, auth, prefix,
                                          "Trái Đất quay quanh Mặt Trời. Python là ngôn ngữ lập trình.")
                await consent(client, app, auth, endpoint, options=options(endpoint))
                url = f"{prefix}/sources/{source['id']}/analysis"
                preview, _ = await request(client, app, "GET", url, headers=auth)
                estimate = preview["estimate"]
                self.assertEqual(estimate["decisionEngine"], "jev")
                self.assertEqual(estimate["inputTokens"], sum(estimate["inputByStage"].values()))
                self.assertTrue(all(estimate["inputByStage"].values()))
                self.assertEqual(calls, [])
                job = await analyze(client, app, auth, prefix, source)
                await wait_for_job(client, app, auth, job["id"])
                result, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                self.assertFalse(result["complete"])
                self.assertEqual(result["interruptedStage"], "boundary")
                self.assertEqual(calls, ["boundary"] * 2 + ["content"] + ["identity"] * 2 + ["relation"] * 2)
                status, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(status["publishedNotes"], 2)
                self.assertEqual(status["missing"][0]["code"], "MODEL_OUTPUT_INVALID")
                calls.clear()
                writes.clear()
                retry, _ = await request(client, app, "POST", url + "/retry", headers=auth, expected=202, json={})
                await wait_for_job(client, app, auth, retry["id"])
                self.assertNotIn("content", calls)
                self.assertEqual(writes, [])
                healthy = True
                calls.clear()
                with patch.dict(policy.JEV_THRESHOLDS, content=.9):
                    retry, _ = await request(client, app, "POST", url + "/retry", headers=auth, expected=202, json={})
                    await wait_for_job(client, app, auth, retry["id"])
                final, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(final["missing"], [])
                self.assertEqual(calls, ["boundary", "content", "identity", "relation"])
                self.assertEqual(writes, ["semantic_write"])
                stored = json.loads(app.store.one("SELECT result_json FROM study_chunks")[0])["semantic"]
                self.assertTrue(stored["fingerprint"])
                self.assertTrue(all(value["probabilities"] for value in stored["answers"].values()))
                self.assertNotIn("notes", stored)
                trace = check_trace(app.store, source["activeRevisionId"])
                self.assertEqual(trace, stored)
                self.assertEqual(trace["provenance"]["model"], "fixture-jev")
                self.assertEqual(trace["provenance"]["provider"], "custom")
                self.assertNotIn(endpoint, compact(trace))
                self.assertNotIn("Trái Đất", compact(trace))
                for key, item in trace["answers"].items():
                    self.assertEqual((item["selectedProbability"], item["providerConfidence"]), (1, .13))
                    if key.startswith("content:"):
                        self.assertEqual(item["threshold"], .9)

    async def test_manual_outline_and_multi_relation_retry_share_the_semantic_pipeline(self):
        calls, contexts = [], []
        repair = False
        broken_outline = False

        async def classify(call):
            body = await call.json()
            questions = body["questions"]
            if "check" in questions:
                return web.json_response({"answers": {"check": {"noul": 1}}})
            calls.append(list(questions))
            if broken_outline and any(key.startswith("type_") for key in questions):
                return web.json_response({"answers": {}})
            excerpts = {unit["id"]: unit for unit in body["state"].get("excerpts", [])}
            answers = {}
            for key, q in questions.items():
                task, *ids = key.split(":")
                if key.startswith("start_"):
                    answers[key] = {"noul": float(key == "start_b0")}
                    continue
                if key.startswith("type_"):
                    label = "heading" if key == "type_b0" else "paragraph"
                elif task == "content":
                    unit = excerpts[ids[0]]
                    if unit["text"] == "Restore guide":
                        label = "noise"
                    else:
                        label = "content"
                        contexts.append(unit["context"])
                elif task == "relation":
                    if ids[-1] == "causes" and not repair:
                        continue
                    label = {"part_of": "part_of_forward", "prerequisite": "prerequisite_forward",
                             "causes": "no_relation", "compares_with": "compares_with"}[ids[-1]]
                else:
                    label = {"boundary": "new_topic", "identity": "different_idea"}[task]
                answers[key] = choice(q, label)
            return web.json_response({"answers": answers})

        async def write(body):
            return {"notes": [{"id": item["id"], "title": item["excerpts"][0]["text"],
                               "summary": item["excerpts"][0]["text"], "markdown": ""}
                              for item in body["ideas"]]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(write, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                book, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                        json={"name": "Outline"})
                prefix = f"/notebooks/{book['id']}"
                text = "Restore guide\n\nVerify the backup.\n\nRestore the backup."
                source = await add_source(client, app, auth, prefix, text)
                await consent(client, app, auth, endpoint, options=options(endpoint))
                url = f"{prefix}/sources/{source['id']}/analysis"
                body = {"sourceIds": [source["id"]], "outputLang": "en", "allowInferred": False,
                        "structureOptions": {"extractConcepts": True}}
                job, _ = await request(client, app, "POST", prefix + "/extractions", expected=202,
                                       headers=auth, json=body)
                await wait_for_job(client, app, auth, job["id"])
                status, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(status["semanticEngine"], "jev")
                self.assertEqual(status["draftOutline"]["entries"][0]["label"], "Restore guide")
                self.assertEqual(contexts, ["Restore guide"] * 2)
                self.assertEqual(status["interruptedStage"], "relation")
                self.assertEqual(status["usage"]["requests"], len(calls) + 1)
                self.assertEqual(len(calls[-1]), 1)
                missing = calls[-1]
                self.assertTrue(missing[0].endswith(":causes"))
                repair = True
                calls.clear()
                retry, _ = await request(client, app, "POST", url + "/retry", headers=auth, expected=202, json={})
                await wait_for_job(client, app, auth, retry["id"])
                final, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(final["missing"], [])
                self.assertEqual(final["draftOutline"], status["draftOutline"])
                self.assertEqual(calls, [missing])
                self.assertEqual(final["usage"]["requests"], 1)
                types = app.store.all("""SELECT coalesce(sr.type, sc.type) FROM study_claims sc
                                         LEFT JOIN semantic_relations sr ON sr.claim_id=sc.claim_id""")
                self.assertCountEqual([row[0] for row in types], ["includes", "prerequisite", "compares_with"])
                self.assertEqual(app.store.all("PRAGMA foreign_key_check"), [])

                # A failed outline on unstructured input cannot overwrite the earlier graph.
                previous = app.store.one("SELECT nodes_json FROM semantic_sources")[0]
                trace = check_trace(app.store, source["activeRevisionId"])
                claims = [item for item in trace["publication"]["claimCandidates"] if item["field"] == "relation"]
                for key, record in trace["answers"].items():
                    batch = trace["batches"][record["batch"]]
                    self.assertEqual(batch["jobId"], retry["id"] if key in missing else job["id"])
                self.assertEqual({item["targetId"] for item in claims},
                                 {row[0] for row in app.store.all("SELECT id FROM relation_claims")})
                self.assertEqual({item["decisionId"].split(":")[-1] for item in claims},
                                 {"part_of", "prerequisite", "compares_with"})
                self.assertTrue(all(item["verificationStatus"] == "unverified" for item in claims))
                self.assertNotIn("Restore guide", compact(trace))
                broken_outline = True
                replacement, _ = await request(client, app, "POST", url + "/reanalyze", headers=auth, expected=202,
                                               json={"structureOptions": {"extractConcepts": True}})
                await wait_for_job(client, app, auth, replacement["id"])
                degraded, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(degraded["draftOutline"]["warnings"], ["MODEL_OUTPUT_INVALID"])
                self.assertTrue(degraded["replacing"])
                self.assertEqual(app.store.one("SELECT nodes_json FROM semantic_sources")[0], previous)
                self.assertEqual(check_trace(app.store, source["activeRevisionId"]), trace)
                broken_outline = False
                again, _ = await request(client, app, "POST", url + "/retry", headers=auth, expected=202, json={})
                await wait_for_job(client, app, auth, again["id"])
                restored, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(restored["missing"], [])
                self.assertEqual(restored["draftOutline"], status["draftOutline"])
                latest = check_trace(app.store, source["activeRevisionId"])
                self.assertNotEqual(latest["provenance"]["runId"], trace["provenance"]["runId"])
                self.assertEqual(latest["publication"]["jobId"], again["id"])
                self.assertNotIn("publishedSemantic", json.loads(app.store.one("SELECT result_json FROM study_chunks")[0]))
