import tempfile
import unittest

from aiohttp import ClientSession, web

from apps.local import study_extraction
from apps.local.graph import reading_groups
from apps.local.server import serve
from test_analysis import add_source, analyze, consent, provider, wait_for_job
from test_local_backend import authenticate, request


class GraphBrowseTests(unittest.IsolatedAsyncioTestCase):
    def test_unstructured_ranges_have_bounded_lossless_membership(self):
        for size in (25, 307, 1000, 10000):
            nodes = {str(i): {"label": f"Chủ đề {i:05}"} for i in range(size)}
            groups = reading_groups(None, list(reversed(nodes)), nodes, {}, {}, "notebook", "vi")
            self.assertLessEqual(len(groups), 199)
            self.assertLessEqual(max(len(ids) for _, ids in groups.values()), 199)
            self.assertEqual([item for _, members in groups.values() for item in members], list(nodes))

    async def test_wide_notebook_preserves_all_citations_beyond_projection_limit(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Lịch sử"})
                identifier = notebook["id"]
                prefix = f"/notebooks/{identifier}"
                # Different headings, duplicate heading names and non-BMP offsets.
                names = ["Mở đầu", "Lịch sử", "Kết quả", "Lịch sử"]
                text = "".join(f"## {name}\n" + "".join(f"💡 {i:03d}\n" for i in range(j*55, (j+1)*55))
                               for j, name in enumerate(names))
                source = await add_source(client, app, auth, prefix, text)
                chunk = app.store.one("SELECT id,text FROM chunks WHERE notebook_id=?", identifier)
                expected = []
                with app.store.transaction():
                    for i in range(220):
                        label = f"💡 {i:03d}"
                        pos = chunk["text"].index(label)
                        quote = (pos, pos + len(label), label)
                        if i == 1:
                            other = "💡 119"
                            at = chunk["text"].index(other)
                            anchors = [quote, (at, at + len(other), other)]
                        else:
                            anchors = [quote]
                        key, _ = study_extraction.save_node(app.store, identifier, chunk["id"],
                            {"anchors": anchors, "name": label, "kind": "concept", "definition": label, "md": ""},
                            "vi", 2, f"test:{i}", semantic=True)
                        expected.append(key)
                url = prefix + "/graph/projection?depth=all"
                original, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(len(original["nodes"]), 200)
                root_view, _ = await request(client, app, "GET", url + "&browse=overview", headers=auth)
                self.assertEqual(root_view["scopeNodes"], 221)
                groups = [node for node in root_view["nodes"] if node["kind"] == "section"]
                self.assertEqual([g["label"] for g in groups], names)
                seen = []
                for group in groups:
                    branch, _ = await request(client, app, "GET", url + "&browse=" + group["id"], headers=auth)
                    self.assertEqual(branch["sectionLabel"], group["label"])
                    self.assertEqual(group["count"], 55)
                    seen.extend(n["id"] for n in branch["nodes"] if n["kind"] == "concept")
                self.assertEqual(seen, expected)
                source_url = url + "&kind=source&id=" + source["id"] + "&browse="
                by_source, _ = await request(client, app, "GET", source_url + "overview", headers=auth)
                self.assertEqual(by_source["nodes"][0]["id"], source["id"])
                self.assertEqual(len(by_source["edges"]), len(names))
                selected, _ = await request(client, app, "GET", source_url + by_source["nodes"][1]["id"], headers=auth)
                self.assertEqual([item["to"] for item in selected["edges"]], expected[:55])
                stale, _ = await request(client, app, "GET", url + "&browse=" + by_source["nodes"][1]["id"], headers=auth)
                self.assertEqual(stale, root_view)
                hidden, _ = await request(client, app, "GET", url + "&browse=overview&drafts=hide", headers=auth)
                self.assertEqual(hidden["totalNodes"], 1)
                again, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(again, original)
                self.assertEqual(app.store.one("SELECT COUNT(*) FROM concept_content_evidence")[0], 221)
                self.assertEqual(app.store.one("SELECT COUNT(*) FROM relations")[0], 0)

    async def test_quota_keeps_first_group_and_retry_only_writes_remaining_notes(self):
        writes = []
        stopped = True

        async def respond(body):
            if body["task"] == "semantic_decisions":
                labels = {"content": "content", "identity": "different_idea", "relation": "no_relation"}
                return {"answers": [{"id": k, "choice": labels[k.split(":")[0]]} for k in body["questions"]]}
            writes.append([idea["id"] for idea in body["ideas"]])
            if stopped and len(writes) == 2:
                return web.json_response({"error": {"code": "insufficient_quota"}}, status=429)
            return {"notes": [{"id": idea["id"], "title": "Energy sample", "summary": idea["excerpts"][0]["text"],
                               "markdown": ""} for idea in body["ideas"]]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(respond) as endpoint, serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Physics"})
                prefix = f"/notebooks/{notebook['id']}"
                source = await add_source(client, app, auth, prefix,
                                          "# Energy\n" + "\n".join(f"Energy in sample {i}." for i in range(14)))
                await consent(client, app, auth, endpoint)
                job = await analyze(client, app, auth, prefix, source)
                await wait_for_job(client, app, auth, job["id"])
                url = f"{prefix}/sources/{source['id']}/analysis"
                status, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(status["interruptedStage"], "writing")
                self.assertEqual(status["publishedNotes"], 6)
                self.assertEqual(status["missing"][0]["code"], "MODEL_QUOTA")
                self.assertEqual(status["missing"][0]["unclassified"][0]["context"], "Energy")
                self.assertTrue(any(key.startswith("g") for key in writes[0]))
                self.assertGreater(app.store.one("SELECT COUNT(*) FROM relations")[0], 0)
                stopped = False
                retry, _ = await request(client, app, "POST", url + "/retry", headers=auth, expected=202, json={})
                await wait_for_job(client, app, auth, retry["id"])
                final, _ = await request(client, app, "GET", url, headers=auth)
                self.assertEqual(final["missing"], [])
                self.assertFalse(set(writes[0]).intersection(key for batch in writes[2:] for key in batch))
