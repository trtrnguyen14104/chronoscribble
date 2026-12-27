import unittest
from types import SimpleNamespace
from apps.local import semantic_graph as graph, semantic_publication
from apps.local.semantic_analysis import supported_note
from apps.local.extraction import Extraction
from test_semantic_integrity import WorkspaceCase
from tools.benchmark_semantic_baseline import SPEC


class Notes(unittest.TestCase):
    def setUp(self):
        self.results = {}
        for label, source, text in SPEC['probes']:
            self.assertNotIn(label, self.results)
            self.results[label] = supported_note({'excerpts':[{'text':source}]},
                                                dict(title='Note', summary=text, markdown=text))

        self.assertEqual(len(self.results), 16)
        self.assertTrue(all(label in self.results for label in (
            'SEM01_unit', 'SEM02_direction', 'SEM03_percent', 'SEM04_comparison', 'SEM05_cause',
            'SEM06_roles', 'SEM07_binding', 'SEM08_units', 'SEM09_percentage_points')))
        self.assertTrue(all(type(value) is bool for value in self.results.values()))
        self.assertEqual({k.split('_')[0] for k in self.results if k.startswith('SEM')},
                         {f'SEM{i:02}' for i in range(1, 10)})

    def test_controls(self):
        for key, result in self.results.items():
            if not key.startswith('SEM'):
                with self.subTest(key=key):
                    self.assertEqual(result,key.startswith('valid'))

    def test_characterize_writer_and_parent(self):
        ids = list('abcdefghij')
        definitions, _, notes = graph.draft_plan(dict(groups={'a':ids},edges=[],sections={}),
                                                {k:dict(text=k) for k in ids})
        self.assertEqual(len(definitions['a']['members']),10)
        self.assertEqual([x['text'] for x in notes[0]['excerpts']],ids[:8])
        choices = {('a',p,'part_of'):'part_of_forward' for p in 'bc'}
        self.assertEqual(graph.relationships(choices,ids,{('a','b'):1,('a','c'):0}),[('a','b','part_of')])

    @unittest.expectedFailure
    def test_SEM01_PR06_unit(self):
        self.assertFalse(self.results['SEM01_unit'])

    @unittest.expectedFailure
    def test_SEM02_PR06_direction(self):
        self.assertFalse(self.results['SEM02_direction'])

    @unittest.expectedFailure
    def test_SEM03_PR06_percent(self):
        self.assertFalse(self.results['SEM03_percent'])

    @unittest.expectedFailure
    def test_SEM04_PR06_comparison(self):
        self.assertFalse(self.results['SEM04_comparison'])

    @unittest.expectedFailure
    def test_SEM05_PR06_cause(self):
        self.assertFalse(self.results['SEM05_cause'])

    @unittest.expectedFailure
    def test_SEM06_PR06_roles(self):
        self.assertFalse(self.results['SEM06_roles'])


    @unittest.expectedFailure
    def test_SEM07_PR06_entity_binding(self):
        self.assertFalse(self.results['SEM07_binding'])

    @unittest.expectedFailure
    def test_SEM08_PR06_unit_binding(self):
        self.assertFalse(self.results['SEM08_units'])

    @unittest.expectedFailure
    def test_SEM09_PR06_percentage_points(self):
        self.assertFalse(self.results['SEM09_percentage_points'])


class Evidence(WorkspaceCase):
    def setUp(self):
        super().setUp()
        worker = SimpleNamespace(store=self.store)
        worker.save_study_relation = lambda *args: Extraction.save_study_relation(worker,*args)
        text = 'Rain fell. A clock ticked.'
        self.store.run('UPDATE chunks SET text=?,source_end=? WHERE id=?',text,len(text),'k')
        by_id = {k:dict(text=text[i:j], start=i,end=j,context='',chunkId='k')
                 for k,i,j in [('a',0,10),('b',11,len(text))]}
        definitions = {k:dict(members=[k],kind='idea') for k in by_id}
        notes = {k:dict(title=v['text'],summary=v['text'],markdown=v['text']) for k,v in by_id.items()}
        semantic_publication.publish(worker,self.n,dict(sourceId='a',revisionId='ra'),
            [dict(id='k',text=text,source_start=0)],definitions,notes,by_id,
            [('a','b','causes')],'en',None,False,[])
        self.assertEqual(self.store.one('SELECT count(*) FROM relation_claims')[0], 1)
        self.assertEqual(self.store.one('SELECT count(DISTINCT content_id) FROM concept_content_evidence')[0], 2)
        self.assertEqual({r[0] for r in self.store.all('SELECT evidence_id FROM concept_content_evidence')},
                         {r[0] for r in self.store.all('SELECT evidence_id FROM relation_claim_evidence')})
        self.claim = self.store.one('SELECT origin,review_status FROM relation_claims')
        self.quotes = {r[0] for r in self.store.all('SELECT quote FROM evidence JOIN relation_claim_evidence ON evidence.id=evidence_id')}

    def test_characterize_endpoint_citations_without_causal_statement(self):
        self.assertEqual(tuple(self.claim),('inferred','pending'))
        self.assertEqual(self.quotes,{'Rain fell.','A clock ticked.'})


class LargeGroup(WorkspaceCase):
    def test_writer_sees_eight_but_publication_cites_ten(self):
        ids = list('abcdefghij')
        text = ' '.join(ids)
        self.store.run("UPDATE chunks SET text=?,source_end=? WHERE id='k'", text, len(text))
        rows = {key: dict(start=i*2, end=i*2+1, text=key, chunkId='k', context='')
                for i, key in enumerate(ids)}
        definitions, edges, subjects = graph.draft_plan(
            dict(groups={'a':ids}, edges=[], sections={}), rows)
        self.assertEqual(len(subjects[0]['excerpts']), 8)
        with self.store.transaction():
            candidates = semantic_publication.publish(SimpleNamespace(store=self.store), self.n,
                dict(sourceId='a', revisionId='ra'), [dict(id='k', text=text, source_start=0)],
                definitions, {'a':dict(title='Group', summary='a', markdown='')},
                rows, edges, 'en', None, False, [])
        self.assertEqual([item['field'] for item in candidates], ['title', 'summary'])
        self.assertTrue(all(item['unitIds'] == ids[:8] for item in candidates))
        self.assertEqual({row[0] for row in self.store.all(
            'SELECT quote FROM evidence JOIN concept_content_evidence ON evidence.id=evidence_id')}, set(ids))
