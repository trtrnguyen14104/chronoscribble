import asyncio
import errno
import json
import sqlite3
import tempfile
import unittest
import unicodedata
import zipfile
from collections import Counter
from contextlib import asynccontextmanager, closing
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession, web

from apps.local.backup import create_archive, write_zip
from apps.local.contracts import Api, AppError, ROOT, compact, read_contract
from apps.local.extraction import check_chunk, omit_exact_overlap
from apps.local.server import serve
from apps.local.workspace import Workspace
from test_local_backend import authenticate, request


@asynccontextmanager
async def provider(extract, *, extraction_payloads=None, classify=None, usage=None):
    async def complete(request):
        payload = await request.json()
        message = payload["messages"][1]["content"]
        properties = payload.get("response_format", {}).get("json_schema", {}).get("schema", {}).get("properties", {})
        if "marker" in properties:
            result = {"marker": properties["marker"]["enum"][0]}
        elif message == "Say hello.":
            result = "Chronoscribble"
        else:
            if extraction_payloads is not None:
                extraction_payloads.append(payload)
            envelope = json.loads(message)
            result = await extract(envelope)
            if isinstance(result, web.Response):
                return result
            if isinstance(result, dict) and "schemaVersion" in result:
                result = study_report(result)
                if envelope["task"] == "supplement" and envelope.get("knownNodes"):
                    known = {node["localId"] for node in envelope["knownNodes"]}
                    result["nodes"] = [node for node in result["nodes"] if node["localId"] not in known]
        text = result if isinstance(result, str) else json.dumps(result)
        return web.json_response({"choices": [{"finish_reason": "stop", "message": {"content": text}}],
                                  **({"usage": usage} if usage is not None else {})})

    app = web.Application()
    app.router.add_post("/v1/chat/completions", complete)
    if classify:
        app.router.add_post("/v1/systemone", classify)
    runner = web.AppRunner(app, shutdown_timeout=1)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        yield f"http://localhost:{runner.addresses[0][1]}/v1"
    finally:
        await runner.cleanup()


async def consent(client, app, headers, endpoint, *, options=None, classifier_error=None):
    path = "/settings/model"
    fixture = {"provider": "openai_compatible", "model": "fixture", "preset": "custom",
               "baseUrl": endpoint, "allowInsecure": False, "useJev": False, "autoAnalyze": False,
               **(options or {})}
    old, _ = await request(client, app, "GET", path, headers=headers)
    saved, _ = await request(client, app, "PATCH", path, headers={**headers, "If-Match": f'"{old["revision"]}"'},
                             json=fixture)
    fixture.pop("jevKey", None)
    denied, _ = await request(client, app, "PATCH", path, expected=409,
                              headers={**headers, "If-Match": f'"{saved["revision"]}"'},
                              json={**fixture, "autoAnalyze": True})
    assert denied["code"] == "MODEL_TEST_REQUIRED"
    probe, _ = await request(client, app, "POST", f"{path}/test", headers=headers)
    assert probe.get("classifierError") == classifier_error, probe
    verified, _ = await request(client, app, "PATCH", path, headers={**headers, "If-Match": f'"{saved["revision"]}"'},
                                json={**fixture, "autoAnalyze": True})
    return fixture, verified


async def add_source(client, app, auth, prefix, text, title="Source"):
    added, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202, headers=auth,
                             json={"title": title, "kind": "text", "text": text, "topicIds": []})
    return added["source"]


async def analyze(client, app, auth, prefix, source, *, expected=202):
    job, _ = await request(client, app, "POST", f"{prefix}/extractions", expected=expected, headers=auth,
                           json={"sourceIds": [source["id"]], "outputLang": "vi", "allowInferred": False})
    return job


async def wait_for_job(client, app, auth, job_id, states=("succeeded", "failed", "canceled")):
    async with asyncio.timeout(15):
        while True:
            job, _ = await request(client, app, "GET", f"/jobs/{job_id}", headers=auth)
            if job["state"] in states:
                return job
            await asyncio.sleep(0.02)


def model_report():
    return json.loads((ROOT / "tests/fixtures/spec/extraction-vi.valid.json").read_bytes())


def study_report(legacy):
    return {
        "lang": legacy["lang"], "warnings": legacy["warnings"],
        "nodes": [{
            "localId": item["localId"], "name": item["name"], "kind": "definition",
            "definition": item["summary"][:160] if item["contentStatus"] == "explained" else "",
            "md": "", "quotes": item["evidenceQuotes"], "blockId": None,
        } for item in legacy["concepts"]],
        "relations": [{
            "fromLocalId": item["fromLocalId"], "toLocalId": item["toLocalId"],
            "type": item["type"], "note": item["label"],
        } for item in legacy["relations"]],
    }


class AnalysisTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # These fixtures exercise the historical heading-based wire contract.
        legacy = patch("apps.local.extraction.Extraction.semantic_engine", return_value=None)
        legacy.start()
        self.addCleanup(legacy.stop)

    async def test_structure_requires_explicit_permission_and_publishes_anchored_drafts(self):
        calls = []
        mode = {"available": True}
        sample = "Bài toán N+1\n\nN+1 tăng số truy vấn.\n\nDataLoader\n\nDataLoader gom các khóa trong một truy vấn."

        async def classify(request):
            body = await request.json()
            if set(body["questions"]) == {"check"}:
                return web.json_response({"answers": {"check": {"noul": 1.0}}})
            if not mode["available"]:
                return web.json_response({}, status=503)
            calls.append(body)
            answers = {}
            labels = {block["id"]: block["text"] for block in body["state"].get("blocks", [])}
            for identifier, question in body["questions"].items():
                options = question.get("criteria", {})
                if identifier.startswith("start_"):
                    answers[identifier] = {"noul": 0.97 if labels[identifier[6:]] in {"Bài toán N+1", "DataLoader"} else 0.02}
                    continue
                if identifier.startswith("type_"):
                    chosen = "heading" if labels[identifier[5:]] in {"Bài toán N+1", "DataLoader"} else "paragraph"
                elif identifier.startswith("c"):
                    chosen = "defined"
                else:
                    chosen = "b0"
                answers[identifier] = {"choice": chosen, "probabilities": {name: float(name == chosen) for name in options}}
            return web.json_response({"answers": answers})

        async def extract(envelope):
            if "source" in envelope:
                return {"candidates": [
                    {"name": "N+1", "quote": "N+1 tăng số truy vấn."},
                    {"name": "Bịa", "quote": "Bịa không có trong tài liệu."},
                ]}
            return {"summaries": [{"id": envelope["items"][0]["id"], "summary": "N+1 tăng số truy vấn."}]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Structure"})
                prefix = f"/notebooks/{notebook['id']}"
                source = await add_source(client, app, auth, prefix, sample)
                path = f"{prefix}/sources/{source['id']}/analysis"
                body = {"sourceIds": [source["id"]], "outputLang": "vi", "allowInferred": False,
                        "structureOptions": {"suggestConcepts": True, "rewriteSummaries": True}}
                await consent(client, app, auth, endpoint)
                denied, _ = await request(client, app, "POST", f"{prefix}/extractions", expected=409,
                                          headers=auth, json=body)
                self.assertEqual(denied["code"], "STRUCTURE_CLASSIFIER_REQUIRED")
                self.assertEqual(calls, [])

                await consent(client, app, auth, endpoint, options={
                    "useJev": True, "jevKey": "fixture-key",
                    "classifierConnection": {"preset": "custom", "model": "fixture-jev", "baseUrl": endpoint.removesuffix("/v1")},
                })
                job, _ = await request(client, app, "POST", f"{prefix}/extractions", expected=202,
                                       headers=auth, json=body)
                self.assertEqual((await wait_for_job(client, app, auth, job["id"]))["state"], "succeeded")
                info, _ = await request(client, app, "GET", path, headers=auth)
                outline = info["draftOutline"]
                self.assertEqual(outline["warnings"], [])
                self.assertEqual(outline["sourceRevisionId"], source["activeRevisionId"])
                title, child = outline["entries"]
                self.assertEqual((title["label"], child["label"], child["parentId"]),
                                 ("Bài toán N+1", "DataLoader", title["id"]))
                for item in outline["entries"]:
                    self.assertEqual(sample[item["start"]:item["end"]], item["label"])
                names = [row[0] for row in app.store.all("SELECT name FROM concept_contents ORDER BY name")]
                self.assertEqual(names, ["Bài toán N+1", "DataLoader", "N+1"])
                self.assertEqual(len(calls), 3)
                chunks = app.store.all("SELECT result_json FROM study_chunks ORDER BY chunk_id")
                self.assertTrue(json.loads(chunks[0][0])["structure"]["entries"])

                mode["available"] = False
                replacement, _ = await request(client, app, "POST", f"{path}/reanalyze", expected=202,
                                               headers=auth, json={"structureOptions": {}})
                await wait_for_job(client, app, auth, replacement["id"])
                info, _ = await request(client, app, "GET", path, headers=auth)
                self.assertEqual(info["draftOutline"]["warnings"], ["MODEL_PROVIDER_BUSY"])
                self.assertEqual(info["draftOutline"]["entries"], [])
                self.assertEqual([row[0] for row in app.store.all("SELECT name FROM concept_contents ORDER BY name")], names)

    async def test_structure_retry_reuses_checkpoint_after_cancel(self):
        classification_count = 0
        entered, released = asyncio.Event(), asyncio.Event()

        async def classify(request):
            nonlocal classification_count
            body = await request.json()
            if "check" in body["questions"]:
                return web.json_response({"answers": {"check": {"noul": 1}}})
            classification_count += 1
            answers = {}
            for identifier, question in body["questions"].items():
                if question["type"] == "noul":
                    answers[identifier] = {"noul": 1}
                else:
                    answers[identifier] = {"choice": "heading", "probabilities": {
                        key: int(key == "heading") for key in question["criteria"]}}
            return web.json_response({"answers": answers})

        async def extract(_):
            entered.set()
            await released.wait()
            return {"candidates": []}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Checkpoint"})
                prefix = f"/notebooks/{notebook['id']}"
                source = await add_source(client, app, auth, prefix, "Dàn ý tiếng Việt")
                await consent(client, app, auth, endpoint, options={
                    "useJev": True, "jevKey": "fixture-key",
                    "classifierConnection": {"preset": "custom", "model": "fixture-jev", "baseUrl": endpoint.removesuffix("/v1")},
                })
                job, _ = await request(client, app, "POST", f"{prefix}/extractions", expected=202, headers=auth,
                                       json={"sourceIds": [source["id"]], "outputLang": "vi", "allowInferred": False,
                                             "structureOptions": {"suggestConcepts": True}})
                try:
                    await asyncio.wait_for(entered.wait(), 5)
                    await request(client, app, "POST", f"/jobs/{job['id']}/cancel", headers=auth, json={})
                    self.assertEqual((await wait_for_job(client, app, auth, job["id"]))["state"], "canceled")
                    self.assertFalse(app.store.all("SELECT * FROM concept_contents"))
                finally:
                    released.set()
                retry, _ = await request(client, app, "POST", f"{prefix}/sources/{source['id']}/analysis/retry",
                                         expected=202, headers=auth, json={})
                self.assertEqual((await wait_for_job(client, app, auth, retry["id"]))["state"], "succeeded")
                self.assertEqual(classification_count, 1)
                self.assertEqual(len(app.store.all("SELECT * FROM concept_contents")), 1)

    async def test_incomplete_chunk_keeps_valid_concepts_and_can_be_retried(self):
        calls = []

        async def extract(envelope):
            calls.append(envelope["task"])
            output = model_report()
            if len(calls) <= 2:
                output["relations"][0]["toLocalId"] = "missing"
            return output

        async with provider(extract) as endpoint:
            with tempfile.TemporaryDirectory() as root:
                async with serve(Path(root), 0) as app, ClientSession() as client:
                    auth = await authenticate(client, app)
                    notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                                headers=auth, json={"name": "Partial review"})
                    prefix = f"/notebooks/{notebook['id']}"
                    quote = model_report()["concepts"][0]["evidenceQuotes"][0]
                    source = await add_source(client, app, auth, prefix, quote)
                    await consent(client, app, auth, endpoint)
                    first = await analyze(client, app, auth, prefix, source)
                    self.assertEqual((await wait_for_job(client, app, auth, first["id"]))["state"], "succeeded")
                    status, _ = await request(client, app, "GET", f"{prefix}/sources/{source['id']}/analysis", headers=auth)
                    self.assertEqual(status["missing"][0]["code"], "MODEL_RELATION_INVALID")
                    concepts, _ = await request(client, app, "GET", f"{prefix}/concepts", headers=auth)
                    self.assertEqual(len(concepts["items"]), 2)
                    self.assertTrue(all(item["contents"][0]["reviewStatus"] == "pending" for item in concepts["items"]))
                    retry, _ = await request(client, app, "POST", f"{prefix}/sources/{source['id']}/analysis/retry",
                                             expected=202, headers=auth, json={})
                    self.assertNotEqual(retry["id"], first["id"])
                    self.assertEqual((await wait_for_job(client, app, auth, retry["id"]))["state"], "succeeded")
                    result, _ = await request(client, app, "GET", f"/jobs/{retry['id']}/result", headers=auth)
                    self.assertTrue(result["complete"])
                    self.assertEqual(calls, ["extract", "supplement", "supplement"])
                    self.assertEqual(app.store.one("SELECT count(*) FROM concepts WHERE status='active'")[0], 2)

    def test_explanations_need_more_than_a_name_and_exact_overlap_is_removed(self):
        schema = read_contract("extraction.schema.json")
        output = model_report()
        original = output["concepts"][0]
        excerpt = original["evidenceQuotes"][0]
        only_name = {**original, "localId": "label_only", "contentStatus": "explained",
                     "evidenceQuotes": [original["name"]]}
        output.update(concepts=[original, only_name], relations=[])
        first = check_chunk(Api(), schema, output, {"id": "first", "text": excerpt}, {"outputLang": "vi"})
        self.assertEqual(first["blockedConceptIds"], ["label_only"])
        copies = []
        for chunk in ("second", "different-occurrence"):
            body = {**output, "concepts": [dict(original)]}
            copies.append(check_chunk(Api(), schema, body, {"id": chunk, "text": excerpt}, {"outputLang": "vi"}))
        omit_exact_overlap([first, *copies], {"first": 10, "second": 10, "different-occurrence": 90})
        self.assertEqual(copies[0]["output"]["concepts"], [])
        self.assertEqual(copies[1]["output"]["concepts"], [original])

    async def test_planned_concepts_recover_long_definition_and_colliding_model_ids(self):
        passages = {
            "URL": ("URL là địa chỉ dùng để định vị tài nguyên.", "URL có thể chỉ tới một trang hoặc một tệp."),
            "HTTP": ("HTTP quy định cách trao đổi yêu cầu và phản hồi.",),
            "FTP": ("FTP được dùng để truyền tệp qua mạng.",),
        }
        text = "\n\n".join(f"## {name + ' là gì?' if name == 'URL' else name}\n\n" + "\n\n".join(quotes)
                             for name, quotes in passages.items())
        long_definition = passages["URL"][0] + " " + (
            "Địa chỉ đó giúp xác định tài nguyên cụ thể và cách truy cập tài nguyên qua mạng. " * 6
        ).strip()
        calls = []

        async def extract(envelope):
            calls.append(envelope)
            nodes = [{"localId": "URL là gì?" if name == "URL" else "transport", "name": name,
                      "kind": "definition", "definition": long_definition if quote == passages["URL"][0] else quote,
                      "md": "Chi tiết bổ sung." if quote == passages["URL"][0] else "", "quotes": [quote], "blockId": None}
                     for name, quotes in passages.items() for quote in quotes]
            return {"lang": "vi", "nodes": nodes if len(calls) == 1 else list(reversed(nodes)), "warnings": [],
                    "relations": [{"fromLocalId": "URL là gì?", "toLocalId": label, "type": "uses", "note": ""}
                                  for label in ("HTTP", "transport")]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Recover model IDs"})
                prefix = f"/notebooks/{notebook['id']}"
                source = await add_source(client, app, auth, prefix, text)
                await consent(client, app, auth, endpoint)
                job = await analyze(client, app, auth, prefix, source)
                await wait_for_job(client, app, auth, job["id"])
                source_path = f"{prefix}/sources/{source['id']}/analysis"
                status, _ = await request(client, app, "GET", source_path, headers=auth)
                self.assertEqual(status["missing"], [])
                self.assertEqual(status["ambiguousRelations"], 1)
                self.assertEqual(len(calls), 1)
                self.assertEqual({slot["name"]: slot["action"] for slot in calls[0]["nodePlan"]},
                                 {name: "create" for name in passages})
                concepts = {row["name"]: row["id"] for row in app.store.all(
                    "SELECT id,json_extract(names_json,'$.vi') AS name FROM concepts WHERE status='active'")}
                self.assertEqual(concepts.keys(), passages.keys())
                contents = app.store.all("""
                    SELECT cc.summary,sc.markdown FROM concept_contents cc JOIN study_content sc ON sc.content_id=cc.id
                    WHERE cc.concept_id=? ORDER BY length(cc.summary) DESC
                """, concepts["URL"])
                self.assertEqual(len(contents), 2)
                self.assertLessEqual(len(contents[0]["summary"]), 480)
                self.assertIn(long_definition, contents[0]["markdown"])
                self.assertIn("Chi tiết bổ sung.", contents[0]["markdown"])
                relations = app.store.all("SELECT from_concept_id,to_concept_id FROM relations")
                self.assertEqual([tuple(row) for row in relations], [(concepts["URL"], concepts["HTTP"])])
                reanalyze, _ = await request(client, app, "POST", f"{source_path}/reanalyze", expected=202,
                                             headers=auth, json={})
                await wait_for_job(client, app, auth, reanalyze["id"])
                self.assertEqual(len(calls), 2)
                self.assertEqual({slot["name"]: slot["action"] for slot in calls[1]["nodePlan"]},
                                 {name: "attach" for name in passages})
                self.assertEqual({row[0] for row in app.store.all("SELECT id FROM concepts WHERE status='active'")},
                                 set(concepts.values()))
                self.assertEqual(app.store.one("SELECT count(*) FROM concept_contents WHERE concept_id=?", concepts["URL"])[0], 2)

    async def test_named_sections_keep_homonyms_separate_even_with_equal_model_ids_and_quotes(self):
        shared_quote = "Each Topic is named for its audience."
        text = ("## MQTT\n\nMQTT delivers broker messages.\n\n### Topic\n\n" + shared_quote +
                "\n\n## Notebook\n\nNotebook organizes study material.\n\n### Topic\n\n" + shared_quote)
        calls = []

        async def extract(envelope):
            calls.append(envelope)
            nodes = []
            for unit in envelope["units"]:
                name = unit["name"]
                quote = text[unit["start"]:unit["end"]].strip()
                nodes.append({"localId": name.lower(), "name": name, "kind": "definition", "definition": quote,
                              "md": "", "quotes": [quote], "blockId": unit["id"]})
            return {"lang": "en", "nodes": nodes, "relations": [], "warnings": []}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Keep distinct source contexts"})
                prefix = f"/notebooks/{notebook['id']}"
                imported, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202, headers=auth,
                                            json={"title": "Two topics", "kind": "markdown", "topicIds": [], "text": text})
                await consent(client, app, auth, endpoint)
                job, _ = await request(client, app, "POST", f"{prefix}/extractions", expected=202, headers=auth,
                                       json={"sourceIds": [imported["source"]["id"]], "outputLang": "en", "allowInferred": False})
                await wait_for_job(client, app, auth, job["id"])
                result, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                self.assertTrue(result["complete"])
                slots = [slot for slot in calls[0]["nodePlan"] if slot["name"] == "Topic"]
                self.assertEqual({slot["parent"] for slot in slots}, {"MQTT", "Notebook"})
                self.assertEqual(len({slot["blockId"] for slot in slots}), 2)
                self.assertEqual(len(calls), 1)
                rows = app.store.all("""
                    SELECT json_extract(parent.names_json,'$.en') AS parent,child.id FROM relations r
                    JOIN concepts parent ON parent.id=r.from_concept_id JOIN concepts child ON child.id=r.to_concept_id
                    WHERE r.type='includes' AND json_extract(child.names_json,'$.en')='Topic'
                """)
                self.assertEqual({row["parent"] for row in rows}, {"MQTT", "Notebook"})
                self.assertEqual(len({row["id"] for row in rows}), 2)

    async def test_external_import_automation_requires_consent_for_each_connection_revision(self):
        async def extract(_):
            return model_report()

        async def classify(_):
            return web.json_response({"answers": {"check": {"noul": 1}}})

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                path = "/settings/model/import-automation"
                initial, _ = await request(client, app, "GET", path, headers=auth)
                await request(client, app, "PATCH", path, expected=409,
                              headers={**auth, "If-Match": f'"{initial["revision"]}"'}, json={"enabled": True})
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Automatic external analysis"})
                prefix = f"/notebooks/{notebook['id']}"
                options = {"useJev": True, "jevKey": "classifier-fixture",
                           "classifierConnection": {"preset": "custom", "baseUrl": endpoint,
                                                    "path": "/systemone", "model": "fixture-jev"}}
                fixture, settings = await consent(client, app, auth, endpoint, options=options)
                text = model_report()["concepts"][0]["evidenceQuotes"][0]
                await add_source(client, app, auth, prefix, f"{text} Before opt-in.")
                self.assertIsNone(app.store.one("SELECT id FROM jobs WHERE kind='extract'"))
                enabled, _ = await request(client, app, "PATCH", path,
                                           headers={**auth, "If-Match": f'"{settings["revision"]}"'}, json={"enabled": True})
                self.assertTrue(enabled["enabled"])
                await add_source(client, app, auth, prefix, f"{text} After opt-in.")
                job_id = app.store.one("SELECT id FROM jobs WHERE kind='extract'")[0]
                self.assertEqual((await wait_for_job(client, app, auth, job_id))["state"], "succeeded")
                changed, _ = await request(client, app, "PATCH", "/settings/model", headers={
                    **auth, "If-Match": f'"{settings["revision"]}"'},
                    json={**fixture, "autoAnalyze": True, "outputTokens": 4096})
                self.assertTrue(changed["autoAnalyze"])
                effective, _ = await request(client, app, "GET", path, headers=auth)
                self.assertFalse(effective["enabled"])
                await add_source(client, app, auth, prefix, f"{text} After model revision changed.")
                self.assertEqual(app.store.one("SELECT COUNT(*) FROM jobs WHERE kind='extract'")[0], 1)

    async def test_test_and_enable_analysis_applies_the_import_choice_after_success(self):
        async def extract(_):
            return model_report()

        with tempfile.TemporaryDirectory() as tmp:
            async with provider(extract) as endpoint, serve(tmp, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                path = "/settings/model"
                settings, _ = await request(client, app, "GET", path, headers=auth)
                fixture = {"provider": "openai_compatible", "model": "fixture", "preset": "custom",
                           "baseUrl": endpoint, "allowInsecure": False, "useJev": False, "autoAnalyze": False}
                for auto_import in ("off", "on"):
                    saved, _ = await request(client, app, "PATCH", path, headers={**auth, "If-Match": f'"{settings["revision"]}"'}, json=fixture)
                    revision_headers = {**auth, "If-Match": f'"{saved["revision"]}"'}
                    activation = f"{path}/test?automaticImports={auto_import}"
                    with patch.object(app.models, "compatible_chat", side_effect=AppError(429, "MODEL_QUOTA", "Quota exceeded")):
                        await request(client, app, "POST", activation, headers=revision_headers, expected=429)
                    self.assertFalse(app.models.settings()["autoAnalyze"])
                    probe, _ = await request(client, app, "POST", activation, headers=revision_headers)
                    settings, _ = await request(client, app, "GET", path, headers=auth)
                    self.assertTrue(settings["verified"] and settings["autoAnalyze"])
                    self.assertEqual(settings["revision"], probe["revision"])
                    preference, _ = await request(client, app, "GET", f"{path}/import-automation", headers=auth)
                    self.assertEqual(preference, {"enabled": auto_import == "on", "revision": probe["revision"]})
                    self.assertIsNotNone(app.extraction.connection())

    async def test_usage_separates_primary_and_jev_probes_with_the_same_model_id(self):
        async def extract(_):
            return model_report()

        classifier_usage = iter(({"input_tokens": 5, "output_tokens": 1}, {"input_tokens": True}))

        async def classify(_):
            return web.json_response({"result": {"answers": {"check": {"noul": 1}}, "usage": next(classifier_usage)}})

        with tempfile.TemporaryDirectory() as root:
            with closing(Workspace(root)) as store:
                store.run("INSERT INTO model_usage (provider,model,input_tokens,output_tokens,requests,unreported) "
                          "VALUES ('openai','old-model',10,4,1,0)")
                store.run("DROP TABLE jev_usage")
                store.run("DELETE FROM schema_migrations WHERE version>=3")
                for name in ("semantic_sources", "semantic_relations", "semantic_topic_links"):
                    store.run(f"DROP TABLE {name}")
            usage = {"prompt_tokens": 12, "completion_tokens": 3}
            async with provider(extract, classify=classify, usage=usage) as base, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                options = {"useJev": True, "jevKey": "classifier-fixture",
                           "classifierConnection": {"preset": "custom", "baseUrl": base,
                                                    "path": "/systemone", "model": "fixture"}}
                await consent(client, app, auth, base, options=options)
                await request(client, app, "POST", "/settings/model/test", headers=auth)
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                rows, _ = await request(client, app, "GET", "/settings/model/usage", headers=auth)
                self.assertCountEqual(rows, [
                    {"provider": "openai", "model": "old-model", "inputTokens": 10,
                     "outputTokens": 4, "requests": 1, "unreported": 0},
                    {"provider": "openai_compatible", "model": "fixture", "preset": "custom", "baseUrl": base,
                     "inputTokens": 24, "outputTokens": 6, "requests": 2, "unreported": 0},
                    {"provider": "jev", "model": "fixture", "preset": "custom", "baseUrl": base + "/systemone",
                     "inputTokens": 5, "outputTokens": 1, "requests": 2, "unreported": 1},
                ])

    async def test_new_import_queues_once_with_an_authorized_loopback_model(self):
        async def extract(_):
            return model_report()

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Automatic local analysis"})
                prefix = f"/notebooks/{notebook['id']}"
                await consent(client, app, auth, endpoint)
                text = model_report()["concepts"][0]["evidenceQuotes"][0]
                source = await add_source(client, app, auth, prefix, text)
                duplicate = await add_source(client, app, auth, prefix, text)
                self.assertEqual(source["id"], duplicate["id"])
                rows = app.store.all("SELECT id FROM jobs WHERE kind='extract'")
                self.assertEqual(len(rows), 1)
                job = await wait_for_job(client, app, auth, rows[0]["id"])
                self.assertEqual(job["state"], "succeeded", job)
                self.assertEqual(app.store.one("SELECT COUNT(*) FROM concepts")[0], 2)
                sources, _ = await request(client, app, "GET", f"{prefix}/sources", headers=auth)
                self.assertFalse(sources["items"][0]["analysis"]["reviewPending"])

    async def test_timeout_reports_the_incomplete_chunk(self):
        calls = []
        release = asyncio.Event()

        async def stalled(envelope):
            calls.append(envelope)
            await release.wait()
            return model_report()

        async with provider(stalled) as endpoint:
            try:
                with tempfile.TemporaryDirectory() as root:
                    async with serve(root, 0) as app, ClientSession() as client:
                        auth = await authenticate(client, app)
                        notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                                    headers=auth, json={"name": "Slow provider"})
                        prefix = f"/notebooks/{notebook['id']}"
                        source = await add_source(client, app, auth, prefix, "Example document.")
                        await consent(client, app, auth, endpoint,
                                      options={"timeoutSeconds": 1, "coldStartTimeoutSeconds": 1})
                        job = await analyze(client, app, auth, prefix, source)
                        self.assertEqual(job["progress"], {"stage": "queued", "completed": 0, "total": 1})
                        job = await wait_for_job(client, app, auth, job["id"])
                        self.assertEqual(job["state"], "succeeded")
                        self.assertEqual(job["progress"]["completed"], 0)
                        status, _ = await request(client, app, "GET", f"{prefix}/sources/{source['id']}/analysis", headers=auth)
                        self.assertEqual(status["missing"][0]["code"], "MODEL_TIMEOUT")
                        self.assertEqual(len(calls), 3)
            finally:
                release.set()

    async def test_jev_topic_classification_and_primary_fallback(self):
        events = []
        mode = "offline"
        output = model_report()
        text = output["concepts"][0]["evidenceQuotes"][0]

        async def extract(envelope):
            events.append((envelope["task"], envelope))
            if envelope["task"] == "classify_topic":
                return {"choice": "unknown" if mode == "invalid" else "topic_1"}
            return output

        async def classify(request):
            self.assertEqual(request.headers.get("Authorization"), "Bearer classifier-fixture")
            payload = await request.json()
            if "check" in payload["questions"]:
                return web.Response(status=503)
            events.append(("jev", payload))
            if mode == "offline":
                return web.Response(status=503)
            return web.json_response({"answers": {"topic": {"choice": "unknown" if mode == "invalid" else "topic_1"}}})

        with tempfile.TemporaryDirectory() as root, self.subTest("optional classifier"):
            async with (
                provider(extract, classify=classify) as endpoint,
                serve(root, 0) as app,
                ClientSession() as client,
            ):
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Classification"})
                prefix = f"/notebooks/{notebook['id']}"
                options = {"useJev": True, "jevKey": "classifier-fixture",
                           "classifierConnection": {"preset": "custom", "baseUrl": endpoint,
                                                    "path": "/systemone", "model": "fixture-jev"}}
                _, settings = await consent(client, app, auth, endpoint, options=options,
                                            classifier_error="MODEL_PROVIDER_BUSY")
                self.assertTrue(settings["verified"] and settings["autoAnalyze"] and settings["useJev"])
                no_topics = await add_source(client, app, auth, prefix, text)
                job = await analyze(client, app, auth, prefix, no_topics)
                self.assertEqual((await wait_for_job(client, app, auth, job["id"]))["state"], "succeeded")
                self.assertEqual([task for task, _ in events], ["extract"])
                selected = None
                for name in ("Databases", "Networking"):
                    selected, _ = await request(client, app, "POST", f"{prefix}/topics", expected=201,
                                                headers=auth, json={"name": name, "sourceIds": [], "conceptIds": []})
                for mode, classifier, tasks in (
                    ("offline", "llm", ["jev", "classify_topic", "extract"]),
                    ("online", "jev", ["jev", "extract"]),
                    ("invalid", "llm", ["jev", "classify_topic", "extract"]),
                ):
                    with self.subTest(mode=mode):
                        events.clear()
                        source = await add_source(client, app, auth, prefix, f"{text} {mode}", title=mode)
                        job = await analyze(client, app, auth, prefix, source)
                        result = await wait_for_job(client, app, auth, job["id"])
                        self.assertEqual(result["state"], "succeeded", result)
                        self.assertEqual([task for task, _ in events], tasks)
                        self.assertEqual(events[0][1]["state"], {"title": source["title"], "excerpt": f"{text} {mode}"})
                        self.assertEqual(events[-1][1]["chunk"]["text"], f"{text} {mode}")
                        draft, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                        self.assertEqual(draft["classifier"], classifier)
                        self.assertEqual(draft["classifierFallback"], mode != "online")
                        if mode == "invalid":
                            self.assertNotIn("topicHint", events[-1][1])
                            self.assertNotIn("topicSuggestion", draft)
                        else:
                            self.assertEqual(events[-1][1]["topicHint"], "Networking")
                            self.assertEqual(draft["topicSuggestion"], {"id": selected["id"], "name": "Networking"})
                        self.assertFalse(app.store.one("SELECT 1 FROM topic_sources WHERE source_id=?", source["id"]))

    async def test_import_analyze_publish_and_restore(self):
        calls = []
        extraction_payloads = []
        output = model_report()
        paragraph = output["concepts"][0]["evidenceQuotes"][0]
        output["concepts"][0]["evidenceQuotes"] = [unicodedata.normalize("NFD", paragraph)]
        output["relations"][0]["label"] = "dùng mô hình truyền thông trong tài liệu này"

        async def extract(envelope):
            calls.append(envelope)
            return "malformed" if len(calls) == 1 else output

        with tempfile.TemporaryDirectory() as tmp, self.subTest("restorable automatically published analysis"):
            root = Path(tmp) / "workspace"
            async with provider(extract, extraction_payloads=extraction_payloads) as endpoint, \
                    serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth, json={"name": "Analysis"})
                prefix = f"/notebooks/{notebook['id']}"
                source = await add_source(client, app, auth, prefix, paragraph)
                chunk_path = f"{prefix}/sources/{source['id']}/revisions/{source['activeRevisionId']}/chunks"
                analysis_path = f"{prefix}/sources/{source['id']}/analysis"
                summary, _ = await request(client, app, "GET", analysis_path, headers=auth)
                self.assertEqual({key: value for key, value in summary.items() if key != "estimate"}, {"job": None, "canAnalyze": False, "blockedReason": "model_not_configured"})
                denied = await analyze(client, app, auth, prefix, source, expected=409)
                self.assertEqual(denied["code"], "MODEL_CONSENT_REQUIRED")
                capabilities, _ = await request(client, app, "GET", "/capabilities", headers=auth)
                self.assertFalse(capabilities["runtimeAvailable"])
                self.assertEqual(calls, [])
                self.assertIsNone(app.store.one("SELECT id FROM jobs WHERE kind='extract'"))

                settings, verified = await consent(client, app, auth, endpoint)
                staged = b"Offline upload after revocation"
                upload, _ = await request(client, app, "POST", f"{prefix}/uploads", expected=201, headers=auth,
                                          json={"fileName":"source.txt","mediaType":"text/plain","byteSize":len(staged)})
                upload_uri = f"{prefix}/uploads/{upload['id']}"
                await request(client, app, "PUT", f"{upload_uri}/content", headers=auth, data=staged)
                revoked, _ = await request(client, app, "PATCH", "/settings/model", json=settings,
                                           headers={**auth, "If-Match": f'"{verified["revision"]}"'})
                summary, _ = await request(client, app, "GET", analysis_path, headers=auth)
                self.assertEqual({key: value for key, value in summary.items() if key != "estimate"}, {"job": None, "canAnalyze": False, "blockedReason": "document_access_required"})
                await request(client, app, "POST", f"{upload_uri}/finalize", expected=202, headers=auth, json={})
                self.assertEqual(calls, [])
                self.assertIsNone(app.store.one("SELECT id FROM jobs WHERE kind='extract'"))
                await request(client, app, "PATCH", "/settings/model", json={**settings, "autoAnalyze": True},
                              headers={**auth, "If-Match": f'"{revoked["revision"]}"'})
                available, _ = await request(client, app, "GET", "/capabilities", headers=auth)
                self.assertTrue(available["runtimeAvailable"])
                summary, _ = await request(client, app, "GET", analysis_path, headers=auth)
                self.assertEqual({key: value for key, value in summary.items() if key != "estimate"}, {"job": None, "canAnalyze": True})

                job = await analyze(client, app, auth, prefix, source)
                duplicate = await analyze(client, app, auth, prefix, source)
                self.assertEqual(job["id"], duplicate["id"])
                finished = await wait_for_job(client, app, auth, job["id"])
                self.assertEqual(finished["state"], "succeeded", finished)
                self.assertEqual([call["task"] for call in calls], ["extract", "supplement"])
                self.assertEqual(calls[0]["chunk"], calls[1]["chunk"])
                self.assertTrue(all("response_format" in payload for payload in extraction_payloads))
                result, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                self.assertTrue(result["complete"])
                concepts, _ = await request(client, app, "GET", f"{prefix}/concepts", headers=auth)
                concept = next(item["id"] for item in concepts["items"] if item["names"]["vi"] == "MQTT")
                relation = app.store.one("SELECT id FROM relations")[0]
                self.assertEqual(app.store.one("SELECT origin FROM relation_claims")[0], "inferred")
                detail, _ = await request(client, app, "GET", f"{prefix}/concepts/{concept}", headers=auth)
                evidence = detail["contents"][0]["evidenceIds"][0]
                point, _ = await request(client, app, "GET", f"{prefix}/evidence/{evidence}/location", headers=auth)
                self.assertEqual(point["sourceRevisionId"], source["activeRevisionId"])
                self.assertEqual(point["end"] - point["start"], len(paragraph))
                plain, _ = await request(client, app, "GET", chunk_path, headers=auth)
                self.assertNotIn("reviewedConcepts", plain["items"][0])
                reviewed, _ = await request(client, app, "GET", f"{chunk_path}?include=reviewedConcepts", headers=auth)
                self.assertIn({"conceptId": concept, "start": point["start"], "end": point["end"]},
                              reviewed["items"][0]["reviewedConcepts"])

                backup, _ = await request(client, app, "POST", "/backups", expected=202, headers=auth,
                                          json={"includeRawSources": True})
                metadata, _ = await request(client, app, "GET", f"/jobs/{backup['id']}/result", headers=auth)
                archive, _ = await request(client, app, "GET", f"/artifacts/{metadata['artifact']['id']}/content", headers=auth)
                self.assertEqual(len(calls), 2)
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                same, _ = await request(client, app, "GET", f"{prefix}/concepts/{concept}", headers=auth)
                self.assertEqual(same, detail)
            async with serve(Path(tmp) / "restore", 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                upload, _ = await request(client, app, "POST", "/restores/upload", expected=201, headers=auth, data=archive)
                validate, _ = await request(client, app, "POST", "/restores/validate", expected=202, headers=auth,
                                            json={"uploadArtifactId": upload["id"]})
                token, _ = await request(client, app, "GET", f"/jobs/{validate['id']}/result", headers=auth)
                await request(client, app, "POST", "/restores/apply", expected=202, headers=auth,
                              json={"validationJobId": validate["id"], "confirmationToken": token["confirmationToken"],
                                    "manifestHash": token["manifestHash"]})
                restored, _ = await request(client, app, "GET", f"{prefix}/concepts/{concept}", headers=auth)
                self.assertEqual(restored, detail)
                self.assertFalse(app.models.settings()["autoAnalyze"])
                await request(client, app, "POST", f"{prefix}/evidence/{evidence}/review", json={"decision": "rejected"},
                              headers={**auth, "If-Match": '"1"'})
                reviewed, _ = await request(client, app, "GET", f"{chunk_path}?include=reviewedConcepts", headers=auth)
                self.assertNotIn(concept, {item["conceptId"] for item in reviewed["items"][0]["reviewedConcepts"]})
                await request(client, app, "DELETE", f"{prefix}/sources/{source['id']}",
                              headers={**auth, "If-Match": f'"{source["revision"]}"'}, expected=204)
                await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth, expected=404)
                await request(client, app, "GET", f"{prefix}/concepts/{concept}", headers=auth, expected=404)
                self.assertIsNone(app.store.one("SELECT id FROM relations WHERE id=?", relation))

    async def test_cancel_and_revoke_in_flight(self):
        started = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def extract(envelope):
            calls.append(envelope)
            started.set()
            await release.wait()
            return model_report()

        async with provider(extract) as endpoint:
            try:
                with tempfile.TemporaryDirectory() as root:
                    async with serve(root, 0) as app, ClientSession() as client:
                        auth = await authenticate(client, app)
                        notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                                    headers=auth, json={"name": "Cancel"})
                        prefix = f"/notebooks/{notebook['id']}"
                        source = await add_source(client, app, auth, prefix, "A document.")
                        settings, verified = await consent(client, app, auth, endpoint)
                        job = await analyze(client, app, auth, prefix, source)
                        await asyncio.wait_for(started.wait(), timeout=3)
                        canceled, _ = await request(client, app, "POST", f"/jobs/{job['id']}/cancel", headers=auth, json={})
                        self.assertEqual(canceled["state"], "canceled")
                        started.clear()
                        other = await analyze(client, app, auth, prefix, source)
                        await asyncio.wait_for(started.wait(), timeout=3)
                        await request(client, app, "PATCH", "/settings/model", json=settings,
                                      headers={**auth, "If-Match": f'"{verified["revision"]}"'})
                        release.set()
                        settled = await wait_for_job(client, app, auth, other["id"])
                        self.assertEqual(settled["error"]["code"], "MODEL_CONFIGURATION_CHANGED")
                        self.assertEqual(len(calls), 2)
                        self.assertIsNone(app.store.one("SELECT 1 FROM extraction_drafts"))
            finally:
                release.set()

    async def test_resume_uses_committed_chunk_checkpoint(self):
        following = asyncio.Event()
        release = asyncio.Event()
        calls = Counter()

        async def extract(envelope):
            chunk = envelope["chunk"]["id"]
            calls[chunk] += 1
            if len(calls) > 1:
                following.set()
                await release.wait()
            return {"schemaVersion": 2, "lang": "vi", "coverage": "no_concepts",
                    "warnings": [], "concepts": [], "relations": []}

        async with provider(extract) as endpoint:
            try:
                with tempfile.TemporaryDirectory() as root:
                    async with serve(root, 0) as app, ClientSession() as client:
                        auth = await authenticate(client, app)
                        notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                                    headers=auth, json={"name": "Resume"})
                        prefix = f"/notebooks/{notebook['id']}"
                        source = await add_source(client, app, auth, prefix, "Chữ thường " * 315)
                        await consent(client, app, auth, endpoint)
                        job = await analyze(client, app, auth, prefix, source)
                        await asyncio.wait_for(following.wait(), timeout=3)
                        self.assertIsNotNone(app.store.one("SELECT 1 FROM study_chunks WHERE state='complete'"))
                    release.set()
                    async with serve(root, 0) as restarted, ClientSession() as client:
                        auth = await authenticate(client, restarted)
                        finished = await wait_for_job(client, restarted, auth, job["id"])
                        self.assertEqual(finished["state"], "succeeded", finished)
                        self.assertEqual(finished["attemptCount"], 2)
                        first, second = list(calls)[:2]
                        self.assertEqual((calls[first], calls[second]), (1, 2))
            finally:
                release.set()

    async def test_legacy_workspace_and_backup_migrate_without_replaying_import_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            root = directory / "legacy"
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth, json={"name": "Legacy"})
                prefix = f"/notebooks/{notebook['id']}"
                source = await add_source(client, app, auth, prefix, "Legacy source.")
                job_id = app.sources.new_job("extract", notebook["id"], {"provider": "connected", "sourceId": source["id"],
                                                                          "revisionId": source["activeRevisionId"]})
                app.store.run("UPDATE model_connection SET auto_analyze=1")
            with closing(sqlite3.connect(root / "workspace.sqlite")) as db:
                db.execute("DROP TABLE schema_migrations")
                db.execute("DROP TABLE jev_usage")
            archive_path = directory / "legacy.zip"
            create_archive(root, directory, archive_path)
            with zipfile.ZipFile(archive_path) as original:
                manifest = json.loads(original.read("manifest.json"))
                manifest["appVersion"] = "0.1.1"
                archive_entries = [(name, original.read(name)) for name in original.namelist() if name != "manifest.json"]
            relabeled = directory / "same-format-different-app-version.zip"
            write_zip(relabeled, [("manifest.json", compact(manifest).encode("utf-8")), *archive_entries])
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                job, _ = await request(client, app, "GET", f"/jobs/{job_id}", headers=auth)
                self.assertEqual(job["error"]["code"], "ANALYSIS_RESTART_REQUIRED")
                same, _ = await request(client, app, "GET", f"{prefix}/sources/{source['id']}", headers=auth)
                self.assertEqual(same, source)
                self.assertEqual(app.store.one("SELECT version FROM schema_migrations")[0], 1)
                self.assertFalse(app.models.settings()["autoAnalyze"])
            before, = root.glob("workspace.before-migration-*.sqlite")
            with closing(sqlite3.connect(before)) as snapshot:
                self.assertEqual(snapshot.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()[0], "queued")
                self.assertEqual(snapshot.execute("SELECT auto_analyze FROM model_connection").fetchone()[0], 1)
            async with serve(directory / "restore", 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                upload, _ = await request(client, app, "POST", "/restores/upload", expected=201, headers=auth,
                                          data=relabeled.read_bytes())
                validation, _ = await request(client, app, "POST", "/restores/validate", expected=202,
                                              headers=auth, json={"uploadArtifactId": upload["id"]})
                summary, _ = await request(client, app, "GET", f"/jobs/{validation['id']}/result", headers=auth)
                await request(client, app, "POST", "/restores/apply", expected=202, headers=auth,
                              json={"validationJobId": validation["id"], "manifestHash": summary["manifestHash"],
                                    "confirmationToken": summary["confirmationToken"]})
                restored, _ = await request(client, app, "GET", f"{prefix}/sources/{source['id']}", headers=auth)
                self.assertEqual(restored, source)
                self.assertEqual(app.store.one("SELECT version FROM schema_migrations")[0], 1)


    async def test_pdf_regression_publishes_each_numbered_section_and_locates_cells(self):
        cases = {
            "Tổng quan bốn kiểu": [("SOAP", "XML (envelope)"), ("REST", "JSON/XML/..."),
                                   ("GraphQL", "JSON, 1 endpoint"), ("RPC (gRPC)", "Protobuf (nhị phân)")],
            "GraphQL căn bản": [("Schema", "Schema mô tả kiểu dữ liệu; resolver là hàm lấy dữ liệu cho từng trường.")],
            "Over-fetching và under-fetching": [("over-fetching", "thừa dữ liệu (over-fetching)")],
            "Vấn đề cần cảnh giác với GraphQL": [("N+1", "N+1: resolver gọi DB cho từng phần tử")],
            "Cách đưa GraphQL vào hệ thống hiện có": [("BFF/gateway", "lớp mỏng (BFF/gateway) bọc các REST/gRPC service")],
            "Chọn nhanh": [("REST", "API công khai, đơn giản, cần cache → REST.")],
        }

        async def extract(envelope):
            chunk = envelope["chunk"]["text"]
            if envelope["task"] == "extract":
                planned = {slot["name"]: slot["parent"] for slot in envelope["nodePlan"]}
                for member, _ in cases["Tổng quan bốn kiểu"]:
                    self.assertEqual(planned[member], "Tổng quan bốn kiểu")
            nodes = []
            for heading, terms in cases.items():
                if heading not in chunk:
                    continue
                for name, quote in terms:
                    if quote in chunk:
                        nodes.append({"localId": f"n{len(nodes)}", "name": name, "kind": "concept",
                                      "definition": "", "md": "", "quotes": [quote], "blockId": None})
            return {"lang": "vi", "nodes": nodes, "relations": [], "warnings": []}

        pdf = ROOT / "tests/fixtures/05_soap_rest_graphql_rpc.pdf"
        raw = pdf.read_bytes()
        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "PDF study"})
                prefix = f"/notebooks/{notebook['id']}"
                await consent(client, app, auth, endpoint)
                upload, _ = await request(client, app, "POST", f"{prefix}/uploads", expected=201, headers=auth,
                                          json={"fileName": pdf.name, "mediaType": "application/pdf", "byteSize": len(raw)})
                uri = f"{prefix}/uploads/{upload['id']}"
                await request(client, app, "PUT", f"{uri}/content", headers=auth, data=raw)
                imported, _ = await request(client, app, "POST", f"{uri}/finalize", expected=202, headers=auth, json={})
                source = imported["source"]
                path = f"{prefix}/sources/{source['id']}/analysis"
                state, _ = await request(client, app, "GET", path, headers=auth)
                await wait_for_job(client, app, auth, state["job"]["id"])
                state, _ = await request(client, app, "GET", path, headers=auth)
                self.assertEqual(state["missing"], [], state)
                concepts, _ = await request(client, app, "GET", f"{prefix}/concepts", headers=auth)
                concepts = concepts["items"]
                self.assertGreaterEqual(len(concepts), 6)
                self.assertFalse(any("Bộ 5/10" in item["names"]["vi"] for item in concepts))
                soap = next(item for item in concepts if item["names"]["vi"] == "SOAP")
                self.assertTrue(any("**Yếu ở**" in note["summary"] for note in soap["contents"]))
                self.assertGreaterEqual(app.store.one("SELECT count(*) FROM study_claims WHERE structural=1")[0], 3)
                for name, quote, page in (("SOAP", "XML (envelope)", 1),
                                           ("REST", "API công khai, đơn giản, cần cache → REST.", 2)):
                    evidence = app.store.one("""
                        SELECT e.id FROM evidence e JOIN concept_content_evidence x ON x.evidence_id=e.id
                        JOIN concept_contents c ON c.id=x.content_id WHERE c.name=? AND e.quote=?
                    """, name, quote)[0]
                    point, _ = await request(client, app, "GET", f"{prefix}/evidence/{evidence}/location", headers=auth)
                    self.assertEqual(point["pdf"][0]["page"], page)
                    if page == 1:
                        self.assertEqual(len(point["pdf"][0]["box"]), 4)

    async def test_exact_pdf_exposes_source_nodes_before_timeout_and_can_recover_old_runs_locally(self):
        entered, release = asyncio.Event(), asyncio.Event()
        calls = 0
        legacy = False

        async def extract(_):
            nonlocal calls
            calls += 1
            if legacy:
                return web.Response(status=402)
            entered.set()
            await release.wait()
            return model_report()

        pdf = ROOT / "tests/fixtures/05_soap_rest_graphql_rpc.pdf"
        raw = pdf.read_bytes()
        main_terms = {"SOAP", "REST", "GraphQL", "RPC (gRPC)"}
        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                await consent(client, app, auth, endpoint, options={"timeoutSeconds": 1, "coldStartTimeoutSeconds": 1})

                async def upload(name):
                    notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                                headers=auth, json={"name": name})
                    prefix = f"/notebooks/{notebook['id']}"
                    upload, _ = await request(client, app, "POST", f"{prefix}/uploads", expected=201, headers=auth,
                                              json={"fileName": pdf.name, "mediaType": "application/pdf", "byteSize": len(raw)})
                    uri = f"{prefix}/uploads/{upload['id']}"
                    await request(client, app, "PUT", f"{uri}/content", headers=auth, data=raw)
                    imported, _ = await request(client, app, "POST", f"{uri}/finalize", expected=202, headers=auth, json={})
                    source = imported["source"]
                    return prefix, f"{prefix}/sources/{source['id']}/analysis", app.sources.analysis_job(notebook["id"], source)["id"]

                async def terms(prefix):
                    view, _ = await request(client, app, "GET", f"{prefix}/graph/projection", headers=auth)
                    return {node["label"] for node in view["nodes"] if node["kind"] == "concept"}

                try:
                    prefix, path, job_id = await upload("Source before model")
                    await asyncio.wait_for(entered.wait(), 3)
                    status, _ = await request(client, app, "GET", path, headers=auth)
                    self.assertTrue(status["sourceDrafts"])
                    self.assertEqual(status["job"]["state"], "running")
                    view, _ = await request(client, app, "GET", f"{prefix}/graph/projection", headers=auth)
                    group = next(node for node in view["nodes"] if node["label"] == "Tổng quan bốn kiểu")
                    self.assertTrue(any(edge["from"] == "notebook" and edge["to"] == group["id"] for edge in view["edges"]))
                    self.assertTrue(main_terms.isdisjoint(await terms(prefix)))
                    branch, _ = await request(client, app, "GET", f"{prefix}/graph/projection?kind=concept&id={group['id']}", headers=auth)
                    self.assertEqual({node["label"] for node in branch["nodes"] if node["parentId"] == group["id"]}, main_terms)
                    self.assertTrue(all(edge["from"] == group["id"] for edge in branch["edges"]))
                    for node in branch["nodes"]:
                        if node["label"] not in main_terms:
                            continue
                        content, _ = await request(client, app, "GET", f"{prefix}/concepts/{node['id']}", headers=auth)
                        note = content["contents"][0]
                        for label in ("Định dạng", "Mô hình", "Hợp đồng", "Hiệu năng", "Mạnh ở", "Yếu ở"):
                            self.assertIn(f"**{label}**", note["summary"])
                        self.assertEqual(len(note["evidenceIds"]), 6)
                    graph_ql = next(node for node in view["nodes"] if node["label"] == "GraphQL căn bản")
                    content, _ = await request(client, app, "GET", f"{prefix}/concepts/{graph_ql['id']}", headers=auth)
                    self.assertGreater(len(content["contents"][0]["summary"]), 400)
                    evidence = app.store.one("""
                        SELECT e.id FROM evidence e JOIN concept_content_evidence x ON x.evidence_id=e.id
                        JOIN concept_contents c ON c.id=x.content_id WHERE c.name='SOAP' AND e.quote='XML (envelope)'
                    """)[0]
                    location, _ = await request(client, app, "GET", f"{prefix}/evidence/{evidence}/location", headers=auth)
                    self.assertEqual(location["pdf"][0]["page"], 1)
                    job = await wait_for_job(client, app, auth, job_id)
                    self.assertEqual(job["progress"]["completed"], 0)
                    status, _ = await request(client, app, "GET", path, headers=auth)
                    self.assertEqual(status["missing"][0]["code"], "MODEL_TIMEOUT")
                    self.assertTrue(status["sourceDrafts"])
                    self.assertEqual(calls, 3)
                finally:
                    release.set()

                legacy = True
                with patch.object(app.extraction, "publish_source_drafts", return_value=None):
                    prefix, path, job_id = await upload("Legacy failure")
                    await wait_for_job(client, app, auth, job_id)
                self.assertEqual(await terms(prefix), set())
                previous_calls = calls
                with patch.object(app.extraction, "connection", return_value=None):
                    for _ in range(2):
                        result, _ = await request(client, app, "POST", f"{path}/retry", expected=202,
                                                  headers=auth, json={"sourceOnly": True})
                        self.assertEqual(result["id"], job_id)
                self.assertIn("Tổng quan bốn kiểu", await terms(prefix))
                self.assertEqual(len(await terms(prefix)), 6)
                self.assertEqual(calls, previous_calls)
                status, _ = await request(client, app, "GET", path, headers=auth)
                self.assertEqual(status["missing"][0]["code"], "MODEL_QUOTA")
                self.assertTrue(status["sourceDrafts"])
                soap = app.store.one("""
                    SELECT cc.id AS content_id, cc.concept_id, e.chunk_id FROM concept_contents cc
                    JOIN concept_content_evidence x ON x.content_id=cc.id JOIN evidence e ON e.id=x.evidence_id
                    WHERE cc.notebook_id=? AND cc.name='SOAP' AND e.quote='XML (envelope)'
                """, prefix.split("/")[-1])
                app.store.run("UPDATE concept_contents SET summary='XML (envelope)' WHERE id=?", soap["content_id"])
                app.store.run("UPDATE study_content SET markdown='XML (envelope)' WHERE content_id=?", soap["content_id"])
                app.store.run("UPDATE study_chunks SET result_json=json_set(result_json,'$.sourceDrafts',json('true')) WHERE chunk_id=?",
                              soap["chunk_id"])
                status, _ = await request(client, app, "GET", path, headers=auth)
                self.assertTrue(status["sourceDraftsOutdated"])
                await request(client, app, "POST", f"{path}/retry", expected=202, headers=auth, json={"sourceOnly": True})
                detail, _ = await request(client, app, "GET", f"{prefix}/concepts/{soap['concept_id']}", headers=auth)
                self.assertEqual(len(detail["contents"]), 1)
                self.assertIn("**Yếu ở**", detail["contents"][0]["summary"])
                status, _ = await request(client, app, "GET", path, headers=auth)
                self.assertNotIn("sourceDraftsOutdated", status)
                self.assertEqual(calls, previous_calls)

    async def test_reanalysis_preserves_old_results_on_quota_and_shared_user_content(self):
        output = model_report()
        paragraph = output["concepts"][0]["evidenceQuotes"][0]
        quota = False

        async def extract(_):
            if quota:
                return web.Response(status=402)
            return output

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Shared study"})
                prefix = f"/notebooks/{notebook['id']}"
                await consent(client, app, auth, endpoint)
                a = await add_source(client, app, auth, prefix, paragraph, title="A")
                b = await add_source(client, app, auth, prefix, paragraph + "\n\nSupplement.", title="B")
                for source in (a, b):
                    row = app.sources.analysis_job(notebook["id"], source)
                    await wait_for_job(client, app, auth, row["id"])
                concepts, _ = await request(client, app, "GET", f"{prefix}/concepts", headers=auth)
                mqtt = next(item for item in concepts["items"] if item["names"]["vi"] == "MQTT")
                self.assertEqual(len(mqtt["contents"]), 2)
                concept_path = f"{prefix}/concepts/{mqtt['id']}"
                manual, _ = await request(client, app, "PATCH", concept_path,
                                          headers={**auth, "If-Match": f'"{mqtt["revision"]}"'},
                                          json={"summary": "Manual summary.", "summaryLang": "vi"})
                self.assertEqual(manual["contents"][0]["summary"], "Manual summary.")
                quota = True
                path = f"{prefix}/sources/{a['id']}/analysis"
                rerun, _ = await request(client, app, "POST", f"{path}/reanalyze", expected=202, headers=auth, json={})
                await wait_for_job(client, app, auth, rerun["id"])
                status, _ = await request(client, app, "GET", path, headers=auth)
                self.assertTrue(status["replacing"])
                self.assertEqual(status["missing"][0]["code"], "MODEL_QUOTA")
                retained, _ = await request(client, app, "GET", concept_path, headers=auth)
                self.assertEqual(retained, manual)
                quota = False
                retry, _ = await request(client, app, "POST", f"{path}/retry", expected=202, headers=auth, json={})
                await wait_for_job(client, app, auth, retry["id"])
                status, _ = await request(client, app, "GET", path, headers=auth)
                self.assertFalse(status["replacing"])
                self.assertEqual(status["missing"], [])
                retained, _ = await request(client, app, "GET", concept_path, headers=auth)
                self.assertEqual(retained["preferredContentId"], manual["preferredContentId"])
                self.assertEqual(retained["contents"][0]["summary"], "Manual summary.")
                self.assertEqual(len(retained["contents"]), 3)


    async def test_heading_hierarchy_crosses_chunk_boundaries(self):
        async def extract(envelope):
            chunk = envelope["chunk"]["text"]
            nodes = []
            for name, quote in (("Schema", "Schema lists typed fields."),
                                ("Resolver", "Resolver retrieves a field value.")):
                if quote in chunk:
                    nodes.append({"localId": name.lower(), "name": name, "kind": "definition",
                                  "definition": quote, "md": "", "quotes": [quote], "blockId": None})
            return {"lang": "en", "nodes": nodes, "relations": [], "warnings": []}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Cross-chunk hierarchy"})
                prefix = f"/notebooks/{notebook['id']}"
                await consent(client, app, auth, endpoint)
                imported, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202, headers=auth,
                                            json={"title": "GraphQL notes", "kind": "markdown", "topicIds": [],
                                                  "text": "# Study\n\n## GraphQL\n\nSchema lists typed fields.\n\n"
                                                          + "x" * 3135 + "\n\n"
                                                          "### Resolver\n\nResolver retrieves a field value."})
                job = app.sources.analysis_job(notebook["id"], imported["source"])
                await wait_for_job(client, app, auth, job["id"])
                record = app.store.one("""
                    SELECT sc.claim_id FROM relations r JOIN relation_claims c ON c.relation_id=r.id
                    JOIN study_claims sc ON sc.claim_id=c.id
                    JOIN concepts p ON p.id=r.from_concept_id JOIN concepts q ON q.id=r.to_concept_id
                    WHERE sc.structural=1 AND sc.type='includes'
                    AND json_extract(p.names_json,'$.en')='GraphQL' AND json_extract(q.names_json,'$.en')='Resolver'
                """)
                self.assertIsNotNone(record)
                locations = app.store.all("""
                    SELECT DISTINCT e.chunk_id FROM relation_claim_evidence x JOIN evidence e ON e.id=x.evidence_id
                    WHERE x.claim_id=?
                """, record[0])
                self.assertEqual(len(locations), 2)

    async def test_rag_study_deduplicates_sections_and_projects_real_parents(self):
        first = (
            "# Hybrid search and rerank in RAG\n\n"
            "## 1. Hybrid Search (Tìm kiếm kết hợp)\n\n"
            "Hybrid Search combines keyword and vector retrieval.\n\n"
            "Hybrid Search broadens the candidate pool.\n\n"
            "- **Sparse Retrieval (Tìm kiếm từ khóa - Lexical):** Sparse Retrieval matches identifiers with BM25.\n"
            "  - *Advantage:* Exact lexical matches.\n"
            "- **Dense Retrieval (Tìm kiếm ngữ nghĩa - Semantic):** Dense Retrieval matches related meanings.\n\n"
        )
        text = (first + "a" * (3190 - len(first)) + "\n\n## 2. Rerank (Xếp hạng lại)\n\n"
                "Rerank scores query and document pairs.\n\n## Workflow\n\n"
                "Candidate Pool holds the initial results.")
        node_specs = (
            ("Hybrid Search", "Hybrid Search combines keyword and vector retrieval.", None),
            ("Hybrid Search", "Hybrid Search broadens the candidate pool.", None),
            ("Sparse Retrieval", "Sparse Retrieval matches identifiers with BM25.", None),
            ("Dense Retrieval", "Dense Retrieval matches related meanings.", "Rerank"),
            ("Rerank", "Rerank scores query and document pairs.", None),
            ("Candidate Pool", "Candidate Pool holds the initial results.", "Hybrid Search"),
        )
        seen = []

        async def extract(envelope):
            chunk = envelope["chunk"]["text"]
            seen.append(envelope)
            nodes = [{"localId": f"n{i}", "name": name, "kind": "definition", "definition": quote,
                      "md": "", "quotes": [quote], "blockId": None, "parent": parent}
                     for i, (name, quote, parent) in enumerate(node_specs) if quote in chunk]
            edges = [{"fromLocalId": "Hybrid Search", "toLocalId": "Rerank", "type": "leads_to", "note": ""}]
            return {"lang": "en", "nodes": nodes, "relations": edges if chunk.startswith("# Hybrid") else [], "warnings": []}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "RAG study"})
                prefix = f"/notebooks/{notebook['id']}"
                await consent(client, app, auth, endpoint)
                imported, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202, headers=auth,
                                            json={"title": "RAG document", "kind": "markdown", "topicIds": [], "text": text})
                source = imported["source"]
                job = app.sources.analysis_job(notebook["id"], source)
                self.assertEqual((await wait_for_job(client, app, auth, job["id"]))["state"], "succeeded")
                state, _ = await request(client, app, "GET", f"{prefix}/sources/{source['id']}/analysis", headers=auth)
                self.assertEqual(state["missing"], [])
                self.assertEqual(len(seen), 2)
                self.assertIn("Rerank", {node["name"] for node in seen[0]["knownNodes"]})
                self.assertIn("Hybrid Search", {node["name"] for node in seen[1]["knownNodes"]})

                graph = f"{prefix}/graph/projection?lang=en"
                overview, _ = await request(client, app, "GET", graph, headers=auth)
                self.assertEqual({node["label"] for node in overview["nodes"] if node["kind"] == "concept"},
                                 {"Hybrid Search", "Rerank"})
                hybrid = next(node["id"] for node in overview["nodes"] if node["label"] == "Hybrid Search")
                self.assertEqual(sum(edge["from"] == "notebook" for edge in overview["edges"]), 2)
                self.assertEqual([edge["tone"] for edge in overview["edges"] if edge["kind"] == "relation"], ["inferred"])
                branch, _ = await request(client, app, "GET", f"{graph}&depth=limited&kind=concept&id={hybrid}", headers=auth)
                children = {node["label"]: node for node in branch["nodes"] if node["id"] != hybrid}
                self.assertEqual(children.keys(), {"Sparse Retrieval", "Dense Retrieval", "Candidate Pool"})
                self.assertTrue(all(node["parentId"] == hybrid and node["depth"] == 1 for node in children.values()))
                tree, _ = await request(client, app, "GET", f"{prefix}/tree", headers=auth)
                placements = {note["id"]: note for note in tree["notes"]}
                self.assertEqual(placements[hybrid], {"id": hybrid, "parentId": None, "sourceId": source["id"]})
                for child in children.values():
                    self.assertEqual(placements[child["id"]],
                                     {"id": child["id"], "parentId": hybrid, "sourceId": source["id"]})
                dense = children["Dense Retrieval"]["id"]
                focused, _ = await request(client, app, "GET", f"{graph}&depth=limited&kind=concept&id={dense}", headers=auth)
                self.assertEqual([node["label"] for node in focused["nodes"]], ["Dense Retrieval"])
                self.assertEqual(focused["parent"], {"id": hybrid, "kind": "concept", "label": "Hybrid Search"})
                self.assertEqual(app.store.one("SELECT count(*) FROM concept_contents WHERE concept_id=?", hybrid)[0], 2)

    async def test_rate_limited_attempt_does_not_consume_the_content_supplement(self):
        calls = []

        async def extract(envelope):
            calls.append(envelope["task"])
            if len(calls) == 1:
                return web.Response(status=429, headers={"Retry-After": "1"})
            if len(calls) == 2:
                return "malformed"
            return model_report()

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                            json={"name": "Rate limit"})
                prefix = f"/notebooks/{notebook['id']}"
                await consent(client, app, auth, endpoint)
                source = await add_source(client, app, auth, prefix, model_report()["concepts"][0]["evidenceQuotes"][0])
                row = app.sources.analysis_job(notebook["id"], source)
                finished = await wait_for_job(client, app, auth, row["id"])
                self.assertEqual(calls, ["extract", "extract", "supplement"])
                self.assertEqual(finished["progress"]["completed"], 1)

    def test_unknown_workspace_schema_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            store = Workspace(root)
            store.create_notebook("Preserve")
            store.close()
            path = Path(root) / "workspace.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE unknown_data (value TEXT)")
            with self.assertRaises(AppError) as captured:
                Workspace(root)
            self.assertEqual(captured.exception.code, "UNSUPPORTED_SCHEMA")
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT name FROM notebooks").fetchone()[0], "Preserve")

    def test_snapshot_failure_leaves_workspace_unmigrated(self):
        with tempfile.TemporaryDirectory() as root:
            store = Workspace(root)
            store.create_notebook("Keep this")
            store.close()
            path = Path(root) / "workspace.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("DROP TABLE schema_migrations")
            with patch("apps.local.migrations.snapshot_before_migration", side_effect=OSError(errno.ENOSPC, "test")):
                with self.assertRaises(OSError):
                    Workspace(root)
            with closing(sqlite3.connect(path)) as db:
                self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='schema_migrations'").fetchone())
                self.assertIsNone(db.execute("SELECT 1 FROM app_meta WHERE key='active_service'").fetchone())
                self.assertEqual(db.execute("SELECT name FROM notebooks").fetchone()[0], "Keep this")
            reopened = Workspace(root)
            self.assertEqual(reopened.one("SELECT version FROM schema_migrations")[0], 1)
            reopened.close()

