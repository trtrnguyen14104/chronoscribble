import json
import unittest

from apps.local.sources import normalize_source
from apps.local.study_extraction import structure
from tools.benchmark_documents import GOLD, measure_source


class DocumentQualityTests(unittest.TestCase):
    def test_table_gold_preserves_cells_parents_and_exact_offsets(self):
        for sample in json.loads(GOLD.read_bytes()):
            if "cells" not in sample:
                continue
            with self.subTest(sample=sample["id"]):
                measurement = measure_source(sample, None)
                for dimension in ("cells", "parents"):
                    score = measurement[dimension]
                    self.assertEqual(score["correct"], score["expected"], measurement)
                    self.assertEqual(score["predicted"], score["expected"], measurement)
                self.assertEqual(measurement["exactAnchors"], measurement["anchors"], measurement)

    def test_front_matter_does_not_create_a_heading_or_move_source_offsets(self):
        sample = {"id": "metadata", "split": "regression", "kind": "markdown",
                  "text": "---\ntitle: Catalog\ntoc: true\n---\n\n## Item register\n\nItem register stores the original records.",
                  "groups": ["Item register"]}
        measurement = measure_source(sample, None)
        self.assertEqual(measurement["groups"]["predicted"], 1)
        self.assertEqual(measurement["groups"]["correct"], 1)
        self.assertEqual(measurement["exactAnchors"], 1)

    def test_markdown_offsets_follow_lf_after_unicode_separators_in_code(self):
        for separator in ("\u2028", "\u2029", "\u0085"):
            with self.subTest(separator=separator):
                text = normalize_source(f"```txt\nleft{separator}right\n```\n\n"
                                        "## Catalog\n\nThe catalog lists records.\n\n"
                                        "## Review\n\nReview confirms retention.")
                headings, _ = structure(text)
                self.assertEqual([item["start"] for item in headings],
                                 [text.index("## Catalog"), text.index("## Review")])
                self.assertEqual(text[headings[0]["body"]:headings[0]["end"]].strip(), "The catalog lists records.")
