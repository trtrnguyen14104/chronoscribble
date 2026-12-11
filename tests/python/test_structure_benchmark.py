import json
import unittest
from copy import deepcopy
from unittest.mock import AsyncMock, patch

from tools.benchmark_structure import (
    GOLD, JEV_ENDPOINT, OLLAMA, MeasuredModels, evaluate, live_samples, stability, summarize_candidates,
)


class StructureBenchmarkTests(unittest.IsolatedAsyncioTestCase):
    def test_only_the_three_original_texts_are_in_live_scope(self):
        gold = json.loads(GOLD.read_bytes())
        approved = live_samples(gold)
        self.assertEqual([item["id"] for item in approved], ["chat-vi", "prose-vi", "chat-en"])
        self.assertEqual(sum(len(item["outline"]) for item in approved), 8)
        changed = deepcopy(gold)
        changed[0]["text"] += " Added text."
        with self.assertRaises(ValueError):
            live_samples(changed)

    def test_missing_and_extra_boundaries_and_uncertain_parents_are_visible(self):
        source = "Alpha\nBeta\nGamma\nNoise"
        gold = [["Alpha", None], ["Beta", "Alpha"], ["Gamma", "Beta"]]
        result = {"entries": [
            {"id": "a", "parentId": None, "start": 0, "end": 5, "chunkId": "k0", "needsReview": False},
            {"id": "b", "parentId": None, "start": 6, "end": 10, "chunkId": "k0", "needsReview": True},
            {"id": "d", "parentId": "a", "start": 17, "end": 22, "chunkId": "k0", "needsReview": False},
        ], "errors": []}
        measured = evaluate(source, result, gold, [{"id": "k0", "source_start": 0, "text": source}], {})
        self.assertAlmostEqual(measured["precision"], 2 / 3)
        self.assertAlmostEqual(measured["recall"], 2 / 3)
        self.assertEqual(measured["parentAccuracy"], 0.5)
        self.assertEqual(measured["extra"], ["Noise"])
        self.assertEqual(measured["missed"], ["Gamma"])

    def test_stability_uses_pairs_and_excludes_failed_candidate_runs(self):
        measured = stability([{"a", "b"}, {"a", "b"}, {"a", "c"}])
        self.assertEqual(measured["pairs"], 3)
        self.assertAlmostEqual(measured["exactAgreement"], 1 / 3)
        self.assertAlmostEqual(measured["meanJaccard"], 5 / 9)
        rows = [
            {"case": "a", "run": 1, "gold": ["a"], "methods": {
                "llm": {"names": ["a"], "matched": 1, "predicted": 1}}},
            {"case": "a", "run": 2, "gold": ["a"], "methods": {"llm": {"error": "MODEL_TIMEOUT"}}},
        ]
        summary = summarize_candidates(rows)["llm"]
        self.assertEqual(summary["runs"][1]["scoredCases"], 0)
        self.assertIsNone(summary["stability"]["meanJaccard"])

    async def test_fixed_seed_is_added_to_local_ollama_calls_only(self):
        transport = AsyncMock(return_value={"model": "fixture"})
        with patch("tools.benchmark_structure.ModelSettings.provider_request", transport):
            models = MeasuredModels(seed=42)
            await models.provider_request(f"{OLLAMA}/v1/chat/completions", {}, {"model": "qwen"})
            await models.provider_request(JEV_ENDPOINT, {}, {"model": "jev"})
        self.assertEqual(transport.await_args_list[0].args[2], {"model": "qwen", "seed": 42, "temperature": 0})
        self.assertEqual(transport.await_args_list[1].args[2], {"model": "jev"})
