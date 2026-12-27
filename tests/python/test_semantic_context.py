import unittest
from tools.benchmark_semantic_baseline import probe, preserved, context_metrics, DECISION_INPUT_BYTES


class Context(unittest.TestCase):
    def setUp(self):
        self.single = probe(1, 'isolated')
        self.shared = probe(1, 'shared')
        self.reverse = probe(1, 'isolated', reverse=True)
        self.assertEqual(self.single['representatives'], ('0','20'))
        self.assertTrue(self.shared['main_complete'])
        self.assertEqual(self.reverse['oriented_main'], ('30', '25'))
        self.assertEqual(self.reverse['representatives'], ('0','20'))
        self.assertEqual(self.single['oriented_main'], ('10','30'))

    def test_lineage_requires_oriented_pairs(self):
        pair = ('0', '20')
        ranked = {pair: {'witnessPairs': [{'left':'30', 'right':'25'}]}}
        self.assertEqual(preserved(ranked, pair, [('30','25')]), 1)
        self.assertEqual(preserved(ranked, pair, [('25','30')]), 0)
        self.assertEqual(preserved({pair: 1.0}, pair, [('30','25')]), 0)
        self.assertEqual(self.single['retained'], self.shared['retained'])

    def test_context_denominators(self):
        cases = context_metrics()
        self.assertEqual(len(cases), 20)
        for case in cases:
            self.assertLessEqual(case['max_bytes'], DECISION_INPUT_BYTES)
            self.assertEqual(case['complete'] + case['absent'] + case['truncated'], case['excerpts'])
            self.assertEqual(case['interference'], case['changed']/case['excerpts'])

    def test_controls(self):
        for n in (1,2,3,5):
            with self.subTest(n=n):
                shared = probe(n,'shared')
                self.assertEqual(shared, probe(n,'reordered'))
                self.assertEqual(shared['complete'],2*n)
                limited = probe(n,'limited')
                self.assertGreater(limited['batches'],1)
                self.assertEqual(sum(limited[x] for x in ('complete','absent','truncated')),2*n)
        self.assertEqual(probe(1,'nearby')['truncated'],2)

    @unittest.expectedFailure
    def test_CTX01_PR05_preserve_original_pair(self):
        self.assertEqual(self.single['retained'],1)

    @unittest.expectedFailure
    def test_CTX02_PR05_restore_left_right_orientation(self):
        self.assertEqual(self.reverse['retained'],1)

    @unittest.expectedFailure
    def test_CTX03_PR05_complete_without_neighbors(self):
        self.assertTrue(self.single['main_complete'])
