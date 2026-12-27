import unittest
from tools.benchmark_semantic_baseline import evaluate, metrics, document, SPEC, units


class Retrieval(unittest.TestCase):
    def test_missing_denominators(self):
        result = metrics(1,[],[],[])
        for field in ('identity_recall','relation_recall','reduction'):
            self.assertIsNone(result[field])

    def test_multiple_witnesses_count_each_edge_once(self):
        result = metrics(4,[(0,1),(1,0),(1,2),(0,2)],[(1,0),(2,3)],
                         [([0,1],[2]),([0],[3])])
        self.assertEqual(result['selected'],3)
        for field in ('identity_recall','relation_recall','reduction'):
            self.assertEqual(result[field],0.5)

    def test_retrieval_actually_filters(self):
        for n in SPEC['sizes']:
            rows, same, edges = document(n)
            found = units.candidates(rows)[0]
            self.assertGreater(metrics(n,found,same,edges)['reduction'],0)
            self.assertEqual(found, units.candidates(rows)[0])

    def test_distance_and_unlabeled_precision(self):
        rows = [dict(id=str(i), text='word', context='') for i in range(17)]
        scores = evaluate([(rows, [(0, 1), (0,16)], [([0, 15], [16])])])
        self.assertEqual(scores['far_identity_total'], 1)
        self.assertIsNone(scores['far_relation_recall'])
        self.assertIsNone(scores['precision'])
        self.assertEqual(scores['removed'] + scores['selected'], 136)
