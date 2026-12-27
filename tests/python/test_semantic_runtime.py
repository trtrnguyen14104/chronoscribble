import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession

from apps.local import semantic_units
from apps.local.backup import snapshot
from apps.local.model_settings import DEFAULT_CLASSIFIER
from apps.local.migrations import legacy_ownership
from apps.local.semantic_embeddings import cached_embeddings
from apps.local.server import serve
from apps.local.workspace import Workspace
from tools.benchmark_semantic import GOLD, calibration, expected_choice, prepare, score
from test_analysis import add_source
from test_local_backend import authenticate, request


class SemanticBenchmarkTests(unittest.TestCase):
    def test_relation_triplets_are_scored_with_direction(self):
        case = json.loads(GOLD.read_bytes())[0]
        _, units, align = prepare(case)
        names = {case["rows"][index][1]: key for key, index in align.items()}
        source, kind, target = case["edges"][0]
        a, b = names[source], names[target]
        result = {"groups": {a: [a], b: [b]}, "labels": {}, "boundaries": {}, "edges": [(a, b, kind)]}
        metrics = score(case, units, align, [], result, {a, b})
        self.assertEqual(metrics["relations"][kind], {"expected": 1, "matched": 1, "predicted": 1,
                                                     "precision": 1, "recall": 1, "f1": 1})
        result["edges"] = [(b, a, kind)]
        self.assertEqual(score(case, units, align, [], result, {a, b})["relations"][kind]["matched"], 0)
        rows = [case["rows"][align[key]] for key in (b, a)]
        self.assertEqual(expected_choice("relation", rows, case["edges"]), kind + "_reverse")

    def test_independent_link_calibration_scores_overlapping_types(self):
        case = {"rows": [["x", "A", "one"], ["y", "B", "two"]],
                "edges": [["A", "part_of", "B"], ["B", "prerequisite", "A"]]}
        choices = {"part_of": "part_of_forward", "prerequisite": "prerequisite_reverse", "causes": "no_relation"}
        result = calibration(case, {"a": 0, "b": 1}, {
            f"relation:a:b:{kind}": {"status": "accepted", "choice": label, "probabilities": {label: 1}}
            for kind, label in choices.items()})
        self.assertEqual(result["relation"]["scored"], 3)
        self.assertEqual(result["relation"]["brier"], 0)

    def test_calibration_includes_weak_choices_excludes_missing_probabilities(self):
        case = {"rows": [["x", "A", "one"], ["y", "B", "two"]], "edges": []}
        result = calibration(case, {"a": 0, "b": 1}, {
            "identity:a:b": {"status": "low_confidence", "choice": "same_idea",
                             "probabilities": {"same_idea": .6, "different_idea": .4, "uncertain": 0}},
            "identity:a:c": {"status": "missing"},
            "content:a": {"status": "accepted", "choice": "content"},
        })
        self.assertAlmostEqual(result["identity"]["brier"], .72)
        self.assertAlmostEqual(result["identity"]["ece"], .6)
        self.assertEqual(result["identity"]["abstentionRate"], 1)
        self.assertEqual(result["identity"]["unscored"], 1)
        self.assertIsNone(result["content"]["brier"])
        self.assertIsNone(result["content"]["ece"])


class EmbeddingStorageTests(unittest.IsolatedAsyncioTestCase):
    def test_generation_four_upgrade_preserves_implicit_classifier(self):
        self.assertEqual(DEFAULT_CLASSIFIER["model"], "jev-1.14.0")
        with tempfile.TemporaryDirectory() as tmp:
            with closing(Workspace(tmp)) as store:
                store.run("DROP TABLE semantic_embeddings")
                store.run("DROP TABLE concept_name_edits")
                for table, ddl in legacy_ownership().items():
                    store.run(f"DROP TABLE {table}")
                    store.run(ddl)
                store.run("DELETE FROM schema_migrations WHERE version>=5")
                store.run("UPDATE model_connection SET jev_key=?", b"fixture")
            with closing(Workspace(tmp)) as store:
                self.assertEqual(store.one("SELECT MAX(version) FROM schema_migrations")[0], 7)
                self.assertEqual(json.loads(store.meta("classifier_connection"))["model"], "jev-latest")
                self.assertEqual(store.one("SELECT count(*) FROM semantic_embeddings")[0], 0)
            self.assertTrue(list(Path(tmp).glob("workspace.before-migration-*.sqlite")))

    @unittest.skipUnless(find_spec("numpy") and find_spec("usearch"), "Optional E5 runtime not installed")
    async def test_cache_persists_invalidates_and_follows_source_lifetime(self):
        import numpy as np

        seen = []

        def infer(units, root, version):
            seen.append([unit["text"] for unit in units])
            return np.eye(len(units), 384, dtype=np.float32)

        with tempfile.TemporaryDirectory() as tmp, patch.object(semantic_units, "embed_units", infer):
            root = Path(tmp) / "workspace"
            model = Path(tmp) / "model"
            model.mkdir()
            (model / "model.onnx").write_bytes(b"fixture")
            (model / "tokenizer.json").write_bytes(b"tokenizer")
            units = [{"text": text} for text in ("alpha", "beta", "alpha")]
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                book, _ = await request(client, app, "POST", "/notebooks", expected=201, headers=auth,
                                        json={"name": "Vectors"})
                prefix = f"/notebooks/{book['id']}"
                source = await add_source(client, app, auth, prefix, "alpha beta alpha")
                revisions = [source["activeRevisionId"]] * len(units)
                vectors = await cached_embeddings(app.store, units, revisions, model, lambda: None)
                self.assertEqual(seen, [["alpha", "beta"]])
                np.testing.assert_array_equal(vectors[0], vectors[2])
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                after = await cached_embeddings(app.store, units[::-1], revisions, model, lambda: None)
                np.testing.assert_array_equal(vectors[::-1], after)
                self.assertEqual(len(seen), 1)
                (model / "tokenizer.json").write_bytes(b"changed tokenizer")
                await cached_embeddings(app.store, units, revisions, model, lambda: None)
                self.assertEqual(len(seen), 2)
                self.assertEqual(app.store.one("SELECT count(*) FROM semantic_embeddings")[0], 2)
                backup = Path(tmp) / "portable.sqlite"
                snapshot(root, backup)
                with closing(sqlite3.connect(backup)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM semantic_embeddings").fetchone()[0], 0)
                await request(client, app, "DELETE", f"{prefix}/sources/{source['id']}", expected=204,
                              headers={**auth, "If-Match": f'"{source["revision"]}"'})
                self.assertEqual(app.store.one("SELECT count(*) FROM semantic_embeddings")[0], 0)
