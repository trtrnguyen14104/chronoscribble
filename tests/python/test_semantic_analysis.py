import json
import tempfile
import unittest

from aiohttp import ClientSession, web

from apps.local import semantic_graph, semantic_topics, semantic_units
from apps.local.semantic_graph import lookup_matches
from provider_fixture import serve
from test_analysis import add_source, analyze, consent, provider, wait_for_job
from test_local_backend import authenticate, request
from test_semantic_contracts import check_trace


class SemanticDecisionsTests(unittest.TestCase):
    def test_sentence_abbreviation_and_table_cells_keep_disjoint_source_ranges(self):
        text = "# Họp\n\nTS. An chốt lịch. An sẽ báo nhóm.\n\n| Tiêu chí | Giá trị |\n| --- | --- |\n| Số lần | 2.5 |"
        units = semantic_units.source_units(text, [{"id": "chunk", "source_start": 0, "text": text}])
        self.assertEqual([item["text"] for item in units], ["TS. An chốt lịch.", "An sẽ báo nhóm.", "Số lần", "2.5"])
        self.assertEqual(len({item["id"] for item in units}), 4)
        self.assertIn("Giá trị", units[-1]["context"])
        self.assertEqual(units[-2]["row"], units[-1]["row"])
        self.assertIn("Giá trị: 2.5", units[-2]["row"])
        for unit in units:
            self.assertEqual(text[unit["start"]:unit["end"]], unit["text"])

    def test_different_idea_blocks_transitive_union(self):
        ids = ["a", "b", "c"]
        result = semantic_graph.group_ideas(ids, dict.fromkeys(ids, "content"), {
            ("a", "b"): "same_idea", ("b", "c"): "same_idea", ("a", "c"): "different_idea",
        }, {("a", "b"): 1})
        self.assertEqual(result, {"a": ["a", "b"], "c": ["c"]})

    def test_prerequisite_and_parent_cycles_are_independently_rejected(self):
        answers = {("a", "b"): "prerequisite_forward", ("b", "c"): "prerequisite_forward",
                   ("a", "c"): "prerequisite_reverse", ("a", "d"): "part_of_forward",
                   ("b", "d"): "part_of_reverse", ("a", "e"): "causes_forward"}
        scores = {("a", "c"): -1}
        self.assertEqual(len(semantic_graph.relationships(answers, "abcde", scores)), 5)
        self.assertFalse(semantic_graph.reaches({"a": ["b", "c"]}, "b", "a"))
        self.assertEqual(semantic_graph.relationships({
            ("a", "b"): "part_of_forward", ("b", "c"): "part_of_forward", ("a", "c"): "part_of_reverse",
        }, "abc", scores), [("a", "b", "part_of"), ("b", "c", "part_of")])

    def test_review_replay_requires_one_unambiguous_source_anchor_set(self):
        before = {"old": {"kind": "idea", "ranges": [[0, 8]], "signatures": ["digest"]}}
        after = {"new": {"kind": "idea", "ranges": [[4, 12]], "signatures": ["digest"]}}
        self.assertEqual(lookup_matches(before, after, False), {"old": "new"})
        self.assertEqual(lookup_matches(before, after, True), {})
        self.assertEqual(lookup_matches(before, {**after, "duplicate": after["new"]}, False), {})

    def test_prerequisites_appear_before_their_dependents(self):
        order = semantic_graph.prerequisite_order({"a": 1, "b": 2, "c": 3}, [("c", "a", "prerequisite")])
        self.assertEqual(list(order), ["b", "c", "a"])


class SemanticAnalysisTests(unittest.IsolatedAsyncioTestCase):
    async def test_jev_owns_decisions_and_topic_review_survives_a_title_change(self):
        decisions_seen, writing_seen = [], []
        replacement = False
        omit_second = False

        async def classify(call):
            body = await call.json()
            if "check" in body["questions"]:
                return web.json_response({"answers": {"check": {"noul": 1.0}}})
            answers = {}
            for key, question in body["questions"].items():
                task = key.split(":")[0]
                decisions_seen.append(task)
                label = {"content": "content", "identity": "same_idea"}[task]
                if task == "content" and omit_second and any(
                    item["text"].startswith("Lịch phát hành") for item in body["state"]["excerpts"]
                ):
                    label = "noise"
                answers[key] = {"choice": label, "probabilities": {
                    option: int(option == label) for option in question["criteria"]
                }}
            return web.json_response({"answers": answers})

        async def write(body):
            writing_seen.append(body["task"])
            return {"notes": [{"id": item["id"], "title": "Đổi tên" if replacement else "Duyệt lịch",
                               "summary": item["excerpts"][0]["text"], "markdown": ""}
                              for item in body["ideas"]]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(write, classify=classify) as endpoint, serve(root, 0) as app, ClientSession() as client:
                headers = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=headers,
                                            json={"name": "Review semantic topic groups"})
                prefix = f"/notebooks/{notebook['id']}"
                topic, _ = await request(client, app, "POST", f"{prefix}/topics", expected=201, headers=headers,
                                         json={"name": "Release", "sourceIds": [], "conceptIds": []})
                await consent(client, app, headers, endpoint, options={"useJev": True, "jevKey": "fixture",
                    "classifierConnection": {"preset": "custom", "baseUrl": endpoint, "path": "/systemone",
                                             "model": "fixture"}})
                sources = []
                for i in range(2):
                    added, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202, headers=headers,
                        json={"title": f"Source {i}", "kind": "text", "text": [
                            "Nhóm đã duyệt lịch phát hành.", "Lịch phát hành đã được nhóm duyệt.",
                        ][i],
                              "topicIds": [topic["id"]]})
                    sources.append(added["source"])
                    job = await analyze(client, app, headers, prefix, sources[-1])
                    ended = await wait_for_job(client, app, headers, job["id"])
                    self.assertEqual(ended["state"], "succeeded", ended)
                    result, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=headers)
                    self.assertTrue(result["complete"])
                self.assertEqual(set(writing_seen), {"semantic_write"})
                self.assertIn("identity", decisions_seen)
                trace = check_trace(app.store, sources[1]["activeRevisionId"])
                comparison, = trace["publication"]["topicDecisions"]
                self.assertEqual(comparison["answer"]["choice"], "same_idea")
                self.assertEqual(comparison["revisionId"], sources[0]["activeRevisionId"])
                self.assertEqual(comparison["topicId"], topic["id"])
                self.assertNotIn("phát hành", json.dumps(trace, ensure_ascii=False))
                graph_url = f"{prefix}/graph/projection?kind=topic&id={topic['id']}"
                graph, _ = await request(client, app, "GET", graph_url, headers=headers)
                pair = graph["groupReviews"][0]
                self.assertEqual(pair["state"], "suggested")
                review_url = f"{prefix}/topics/{topic['id']}/semantic-group-review"
                await request(client, app, "POST", review_url, expected=204, headers=headers,
                              json={"firstId": pair["firstId"], "secondId": pair["secondId"], "accepted": True})
                graph, _ = await request(client, app, "GET", graph_url, headers=headers)
                self.assertEqual(len(graph["ideaGroups"]), 1)
                self.assertEqual(len(next(iter(graph["ideaGroups"].values()))), 2)
                replacement = True
                job, _ = await request(client, app, "POST", f"{prefix}/sources/{sources[1]['id']}/analysis/reanalyze",
                                       expected=202, headers=headers, json={})
                await wait_for_job(client, app, headers, job["id"])
                graph, _ = await request(client, app, "GET", graph_url, headers=headers)
                self.assertEqual(graph["groupReviews"][0]["state"], "accepted")
                self.assertIn("Đổi tên", {node["label"] for node in graph["nodes"]})
                omit_second = True
                job, _ = await request(client, app, "POST", f"{prefix}/sources/{sources[1]['id']}/analysis/reanalyze",
                                       expected=202, headers=headers, json={})
                await wait_for_job(client, app, headers, job["id"])
                graph, _ = await request(client, app, "GET", graph_url, headers=headers)
                self.assertEqual(graph["groupReviews"][0]["state"], "needs_review")
                self.assertNotIn("ideaGroups", graph)
                await request(client, app, "POST", review_url, expected=204, headers=headers,
                              json={"firstId": pair["firstId"], "secondId": pair["secondId"], "accepted": False})
                graph, _ = await request(client, app, "GET", graph_url, headers=headers)
                self.assertNotIn("ideaGroups", graph)

                # The other document's trace must forget references to a purged source.
                omit_second = False
                job, _ = await request(client, app, "POST", f"{prefix}/sources/{sources[1]['id']}/analysis/reanalyze",
                                       expected=202, headers=headers, json={})
                await wait_for_job(client, app, headers, job["id"])
                trace = check_trace(app.store, sources[1]["activeRevisionId"])
                self.assertTrue(trace["publication"]["topicDecisions"])
                await request(client, app, "DELETE", f"{prefix}/sources/{sources[0]['id']}",
                              headers={**headers, "If-Match": f'"{sources[0]["revision"]}"'}, expected=204)
                remaining = check_trace(app.store, sources[1]["activeRevisionId"])
                self.assertEqual(remaining["publication"]["topicDecisions"], [])
                self.assertEqual(remaining["answers"], trace["answers"])
                self.assertNotIn(sources[0]["activeRevisionId"], json.dumps(remaining))
                self.assertFalse(app.store.all("PRAGMA foreign_key_check"))

    async def test_first_upload_shows_partial_graph_then_retry_completes_with_relationship_hops(self):
        allow_last = False
        current_units = ["Đã duyệt lịch phát hành.", "Đã duyệt lịch phát hành lần nữa.",
                         "Nhóm kiểm thử sẽ chạy bộ kiểm thử.", "Triển khai cần qua kiểm thử.", "Worked for 15s"]

        async def extract(request_body):
            if request_body["task"] == "semantic_decisions":
                state = {row["id"]: row["text"] for row in request_body["state"]["excerpts"]}
                answers = []
                for key in request_body["questions"]:
                    task, *members = key.split(":")
                    examples = [state[item] for item in members[:2]]
                    if task == "content":
                        if examples[0] == current_units[3] and not allow_last:
                            continue
                        label = "noise" if examples[0] == current_units[-1] else "content"
                    elif task == "identity":
                        label = "same_idea" if all(item in current_units[:2] for item in examples) else "different_idea"
                    elif members[-1] == "prerequisite" and examples in ([current_units[0], current_units[2]], [current_units[2], current_units[3]]):
                        label = "prerequisite_forward"
                    else:
                        label = "no_relation"
                    answers.append({"id": key, "choice": label})
                return {"answers": answers}
            return {"notes": [{"id": item["id"], "title": item["excerpts"][0]["text"],
                               "summary": item["excerpts"][0]["text"], "markdown": ""}
                              for item in request_body["ideas"]]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(extract) as endpoint, serve(root, 0) as app, ClientSession() as client:
                headers = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=headers,
                                            json={"name": "Semantic"})
                prefix = f"/notebooks/{notebook['id']}"
                # A plain transcript puts several independent ideas below the same heading.
                source = await add_source(client, app, headers, prefix, "## Thảo luận\n\n" + " ".join(current_units[:-1])
                                          + "\n" + current_units[-1])
                await consent(client, app, headers, endpoint)
                job = await analyze(client, app, headers, prefix, source)
                await wait_for_job(client, app, headers, job["id"])
                status_url = f"{prefix}/sources/{source['id']}/analysis"
                status, _ = await request(client, app, "GET", status_url, headers=headers)
                self.assertEqual(status["semanticEngine"], "llm")
                partial = check_trace(app.store, source["activeRevisionId"])
                self.assertFalse(partial["publication"]["complete"])
                self.assertTrue(partial["publication"]["ruleBoundaries"])
                self.assertTrue(all("selectedProbability" not in answer and "providerConfidence" not in answer
                                    for answer in partial["answers"].values()))
                self.assertEqual(status["missing"][0]["unclassified"][0]["text"], current_units[3])
                view, _ = await request(client, app, "GET", f"{prefix}/graph/projection?kind=source&id={source['id']}",
                                        headers=headers)
                self.assertIn(current_units[0], {node["label"] for node in view["nodes"]})
                rows = app.store.all("SELECT id,names_json FROM concepts WHERE status='active'")
                notes = {json.loads(row["names_json"])["vi"]: row["id"] for row in rows}
                self.assertNotIn("Thảo luận", notes)
                self.assertNotIn(current_units[1], notes)
                self.assertNotIn(current_units[-1], notes)
                allow_last = True
                retry, _ = await request(client, app, "POST", f"{status_url}/retry", headers=headers, expected=202,
                                         json={})
                await wait_for_job(client, app, headers, retry["id"])
                status, _ = await request(client, app, "GET", status_url, headers=headers)
                self.assertEqual(status["missing"], [])
                final = check_trace(app.store, source["activeRevisionId"])
                self.assertTrue(final["publication"]["complete"])
                self.assertEqual(partial["provenance"], final["provenance"])
                self.assertNotIn("Thảo luận", json.dumps(final, ensure_ascii=False))
                start = notes[current_units[0]]
                hops, _ = await request(client, app, "GET", f"{prefix}/graph/projection?kind=concept&id={start}&hops=2",
                                        headers=headers)
                self.assertEqual({node["label"] for node in hops["nodes"]}, {*current_units[:1], *current_units[2:4]})
                self.assertEqual(sum(edge["relationType"] == "prerequisite" for edge in hops["edges"]), 2)

    def test_topic_group_components_preserve_original_ids(self):
        self.assertEqual(list(semantic_topics.components([("a", "b"), ("b", "c")])), [["a", "b", "c"]])
