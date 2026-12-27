"""PR04 decision and evidence contracts, exercised without remote providers."""
import json
import unittest
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from apps.local import decision_policy as policy, semantic_contracts as contracts, semantic_decisions as decisions
from apps.local.contracts import compact, formats, read_contract
from apps.local.semantic_analysis import decide, resolve
from tools.benchmark_semantic import calibration


TRACE = read_contract("semantic-trace.schema.json")
RECORD = Draft202012Validator({"$defs": TRACE["$defs"], "$ref": "#/$defs/DecisionRecord"})
KEY, QUESTION = decisions.question("identity", "u0", "u7")


def jev(probability, confidence):
    return {"choice": "same_idea", "confidence": confidence,
            "probabilities": {"same_idea": probability, "different_idea": 1 - probability, "uncertain": 0}}


def check_trace(store, revision):
    result = json.loads(store.one("""SELECT sc.result_json FROM study_chunks sc JOIN chunks c ON c.id=sc.chunk_id
                                    WHERE c.source_revision_id=? ORDER BY c.chunk_index LIMIT 1""", revision)[0])
    trace = contracts.published_trace(result)
    Draft202012Validator(TRACE, format_checker=formats).validate(trace)
    units = trace["provenance"]["units"]
    records = [*trace["answers"].values(), *(t["answer"] for t in trace["publication"]["topicDecisions"])]
    for record in records:
        if not 0 <= record["batch"] < len(trace["batches"]):
            raise AssertionError("Unknown decision batch")
    for candidate in trace["publication"]["claimCandidates"]:
        if any(key not in units for key in candidate["unitIds"]):
            raise AssertionError("Claim references a unit outside its source")
        if "decisionId" in candidate and candidate["decisionId"] not in trace["answers"]:
            raise AssertionError("Claim references an unknown decision")
    return trace


class DecisionContracts(unittest.IsolatedAsyncioTestCase):
    def test_policy_and_ranking_use_selected_probability_only(self):
        for probability, confidence, status in ((.85, .01, "accepted"), (.84, 1, "low_confidence")):
            raw = jev(probability, confidence)
            record = policy.assess("jev", {KEY: raw}, KEY, QUESTION)
            RECORD.validate(record)
            self.assertEqual(record["status"], status)
            self.assertEqual(record["threshold"], .85)
            self.assertEqual(record["selectedProbability"], probability)
            self.assertEqual(record["providerConfidence"], confidence)
            self.assertEqual(policy.ranking_probability(record), probability if status == "accepted" else 0)
            raw["probabilities"].clear()
            self.assertEqual(record["probabilities"]["same_idea"], probability)
            measured = calibration({"rows": [["x", "A", "one"], ["y", "A", "two"]], "edges": []},
                                   {"u0": 0, "u7": 1}, {KEY: record})
            self.assertAlmostEqual(measured["identity"]["ece"], 1 - probability)

    def test_optional_provider_confidence_never_fills_in_for_probabilities(self):
        for value in (None, False, "0.9", -1, 1.5, float("inf"), float("nan")):
            record = policy.assess("jev", {KEY: jev(.9, value)}, KEY, QUESTION)
            self.assertEqual(record["status"], "accepted")
            self.assertNotIn("providerConfidence", record)
            RECORD.validate(record)
        for raw in ({"choice": "same_idea", "confidence": 1}, jev(.2, 1), jev(True, 1), jev(float("nan"), 1)):
            self.assertEqual(policy.assess("jev", {KEY: raw}, KEY, QUESTION), {"status": "invalid"})

    def test_llm_abstention_and_protocol_errors_do_not_invent_scores(self):
        for answers, status in (({}, "missing"), ({KEY: "uncertain"}, "uncertain"),
                                ({KEY: "arbitrary"}, "invalid"), ({KEY: "same_idea"}, "accepted")):
            record = policy.assess("llm", answers, KEY, QUESTION)
            self.assertEqual(set(record) - {"status", "choice"}, set())
            self.assertEqual(record["status"], status)
            RECORD.validate(record)
        raw = {"choice": "uncertain", "probabilities": {"uncertain": .6, "same_idea": .3,
                                                        "different_idea": .1}, "confidence": 0}
        record = policy.assess("jev", {KEY: raw}, KEY, QUESTION)
        self.assertEqual((record["status"], record["selectedProbability"], record["providerConfidence"]),
                         ("uncertain", .6, 0))
        self.assertEqual(policy.ranking_probability(record), 0)

    async def test_repair_captures_actual_batch_without_private_fields(self):
        second, question = decisions.question("identity", "u7", "u14")

        async def ask(_, pending):
            key = next(iter(pending))
            return {key: {**jev(.9, .21), "explanation": "private response"}}

        trace = contracts.DecisionBatches("job")
        records, error = await resolve("jev", ask, lambda subset: {"text": "private text", "size": len(subset)},
                                       {KEY: QUESTION, second: question}, trace=trace)
        self.assertIsNone(error)
        first, repair = (trace.entries[record["batch"]] for record in records.values())
        self.assertEqual([first["attempt"], repair["attempt"]], [1, 2])
        self.assertNotEqual(first["requestHash"], repair["requestHash"])
        self.assertNotIn("private", compact([records, trace.entries]))
        for record in records.values():
            RECORD.validate(record)
            self.assertFalse(RECORD.is_valid({**record, "text": "private text"}))

    async def test_reversing_provider_confidence_does_not_change_parent(self):
        units = [dict(id=key, text=key, context="") for key in "abc"]
        pairs = [(0, 1), (0, 2)]

        async def ask(_, questions):
            answers = {}
            for key, q in questions.items():
                task = key.split(":")[0]
                label = dict(content="content", boundary="new_topic", identity="different_idea",
                             relation="no_relation")[task]
                if key.endswith(":part_of"):
                    label = "part_of_forward"
                selected = .81 if key.startswith("relation:a:b") else .99
                answers[key] = {"choice": label, "confidence": 1 if selected == .81 else 0,
                                "probabilities": {option: selected if option == label else
                                                  (1-selected)/(len(q["criteria"])-1) for option in q["criteria"]}}
            return answers

        result = await decide(units, pairs, {pairs[0]: .99, pairs[1]: .4}, "jev", ask, embedded=False)
        self.assertEqual(result["edges"], [("a", "c", "part_of")])

    def test_legacy_resume_reassesses_original_distribution_without_guessing_confidence(self):
        context = {"engine": "jev", "units": {"u0": {}, "u7": {}}}
        record = jev(.9, .3)
        del record["confidence"]
        stored = {"answers": {KEY: {**record, "status": "accepted", "explanation": "discard"},
                              "content:u99": {"status": "accepted", "choice": "noise"}}}
        batches = contracts.DecisionBatches("job")
        restored = contracts.restored_answers(stored, context, batches)
        self.assertEqual(restored, {KEY: {**record, "status": "accepted", "selectedProbability": .9,
                                         "threshold": .85}})
        for invalid in ({"status": "uncertain"}, {"threshold": .9}, {"selectedProbability": .2}):
            self.assertFalse(contracts.restored_answers({"answers": {KEY: {**restored[KEY], **invalid}}}, context, batches))
        self.assertFalse(contracts.restored_answers({**stored, "provenance": {"policyVersion": -1}}, context, batches))

    def test_batch_replay_drops_bad_links_and_shares_only_sanitized_metadata(self):
        batches = contracts.DecisionBatches("retry")
        original = {"jobId": "00000000-0000-4000-a000-000000000000", "attempt": 1, "requestHash": "b"*64}
        entries = [None, {**original, "requestHash": "private"}, {**original, "raw": "private"}]
        for index in (-1, False, None, 0, 1, 3):
            self.assertIsNone(batches.restore(entries, index))
        self.assertEqual(batches.restore(entries, 2), 0)
        self.assertEqual(batches.restore(entries, 2), 0)
        self.assertEqual(batches.entries, [original])

    def test_provenance_whitelists_only_model_identifiers_and_source_locations(self):
        profile = dict(preset="custom", model="fixture", api_key="private key", base_url="private url")
        units = [dict(id="u0", text="private text", context="private label", row="private row",
                      chunkId="k", start=0, end=12)]
        context = contracts.provenance(dict(semanticEngine="jev", revisionId="r", runId="run"), profile,
                                       SimpleNamespace(classifier=lambda: profile), units, True)
        self.assertNotIn("private", compact(context))
        self.assertEqual(context["units"], {"u0": {"chunkId": "k", "start": 0, "end": 12}})
        self.assertEqual(context["policyVersion"], policy.POLICY_VERSION)
