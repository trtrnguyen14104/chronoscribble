"""Deterministic interleaving at the real write boundary, without provider calls."""
import asyncio
import tempfile
from aiohttp import ClientSession
from provider_fixture import serve
from test_analysis import add_source, analyze, consent, provider, wait_for_job
from test_local_backend import authenticate, request
import json
import unittest
from types import SimpleNamespace
from apps.local import study_extraction as study
from apps.local.extraction import Extraction
from test_semantic_integrity import WorkspaceCase


class NodeCase(WorkspaceCase):
    def publish(self, name):
        node = dict(name=name, definition=name, md=name, kind='concept', anchors=[(0,5,'Alpha')])
        return study.save_node(self.store, self.n, 'k', node, 'en', 2, 'semantic:a:ra:idea', semantic=True)

    def current(self):
        return self.store.one('SELECT names_json,revision,user_note FROM concepts WHERE id=?', self.key)

    def rename(self):
        self.store.run('UPDATE concepts SET names_json=?,revision=revision+1 WHERE id=?',
                       json.dumps({'en':'Manual'}), self.key)

    def setUp(self):
        super().setUp()
        self.key, self.content = self.publish('First')
        self.assertEqual(json.loads(self.current()[0])['en'], 'First')


class Ownership(NodeCase):
    def test_unchanged_then_untouched_update(self):
        self.assertEqual(self.publish('First'), (self.key, self.content))
        self.assertEqual(self.publish('Updated')[0], self.key)
        self.assertEqual(json.loads(self.current()[0])['en'], 'Updated')

    def test_source_guard(self):
        worker = SimpleNamespace(store=self.store)
        for revision, active in [('ra', True), ('rb', False)]:
            self.assertEqual(bool(Extraction.active_revision(worker, self.n,
                             dict(sourceId='a', revisionId=revision))), active)

    def test_user_summary_and_note(self):
        s = self.store
        self.rename()
        s.run("UPDATE concepts SET user_note='mine' WHERE id=?", self.key)
        s.run("UPDATE concept_contents SET origin='user',summary='manual' WHERE id=?", self.content)
        self.assertEqual(self.publish('Next')[0], self.key)
        self.assertEqual(self.current()[2], 'mine')
        self.assertEqual(s.one('SELECT summary FROM concept_contents WHERE id=?', self.content)[0], 'manual')
        self.assertEqual(json.loads(self.current()[0])['en'], 'Manual')


class ManualTitle(NodeCase):
    def setUp(self):
        super().setUp()
        self.rename()
        self.assertEqual(json.loads(self.current()[0])['en'], 'Manual')
        self.assertEqual(self.publish('New AI')[0], self.key)
        self.title = json.loads(self.current()[0])['en']

    @unittest.expectedFailure
    def test_OWN01_PR03_manual_title_survives(self):
        self.assertEqual(self.title, 'Manual')


class InterleavedEdit(NodeCase):
    def setUp(self):
        super().setUp()
        # Snapshot -> committed manual edit -> stale writer. No sleeps or timing assumptions.
        base = self.current()[1]
        suggestion = 'New AI'
        with self.store.transaction():
            self.rename()
        self.assertGreater(self.current()[1], base)
        self.assertEqual(json.loads(self.current()[0])['en'], 'Manual')
        with self.store.transaction():
            self.assertEqual(self.publish(suggestion)[0], self.key)
        self.title = json.loads(self.current()[0])['en']

    @unittest.expectedFailure
    def test_OWN02_PR03_edit_after_snapshot_survives(self):
        self.assertEqual(self.title, 'Manual')


class Accepted(NodeCase):
    def setUp(self):
        super().setUp()
        self.store.run("UPDATE concept_contents SET review_status='accepted',reviewer='local_owner',reviewed_at='t' WHERE id=?", self.content)
        self.store.run("UPDATE evidence SET review_status='accepted',reviewer='local_owner',reviewed_at='t'")
        key, new = self.publish('New AI')
        self.assertEqual(key, self.key)
        self.assertNotEqual(new, self.content)
        sql = "SELECT 1 FROM concept_contents WHERE id=? AND review_status='accepted'"
        self.assertTrue(self.store.one(sql, self.content))
        study.clear_obsolete(self.store, self.n, 'k', {new}, set())
        self.kept = self.store.one(sql, self.content)

    @unittest.expectedFailure
    def test_OWN03_PR03_accepted_content_survives_cleanup(self):
        self.assertTrue(self.kept)


class WorkerEdit(unittest.IsolatedAsyncioTestCase):
    """Pause only the loopback writer, then commit a real HTTP edit before publication."""

    async def asyncSetUp(self):
        waiting, release = asyncio.Event(), asyncio.Event()
        rerun = False

        async def respond(body):
            if body['task'] == 'semantic_decisions':
                return {'answers': [{'id': key, 'choice': 'content'} for key in body['questions']]}
            if rerun:
                waiting.set()
                await asyncio.wait_for(release.wait(), timeout=10)
            return {'notes': [dict(id=item['id'], title='Updated' if rerun else 'First',
                                   summary=item['excerpts'][0]['text'], markdown='')
                              for item in body['ideas']]}

        with tempfile.TemporaryDirectory() as root:
            async with provider(respond) as endpoint, serve(root, 0) as app, ClientSession() as client:
                h = await authenticate(client, app)
                book, _ = await request(client, app, 'POST', '/notebooks', headers=h,
                                        expected=201, json={'name': 'Ownership'})
                prefix = '/notebooks/' + book['id']
                src = await add_source(client, app, h, prefix, 'Bộ nhớ lưu phản hồi.')
                await consent(client, app, h, endpoint)
                first = await analyze(client, app, h, prefix, src)
                self.assertEqual((await wait_for_job(client, app, h, first['id']))['state'], 'succeeded')
                ids = app.store.all("SELECT id FROM concepts WHERE status='active'")
                self.assertEqual(len(ids), 1)
                url = prefix + '/concepts/' + ids[0][0]
                old, _ = await request(client, app, 'GET', url, headers=h)
                self.assertEqual(list(old['names'].values()), ['First'])
                lang = next(iter(old['names']))
                rerun = True
                job, _ = await request(client, app, 'POST', prefix + '/sources/' + src['id'] +
                                       '/analysis/reanalyze', headers=h, expected=202, json={})
                try:
                    await asyncio.wait_for(waiting.wait(), timeout=10)
                    edited, _ = await request(client, app, 'PATCH', url,
                        headers={**h, 'If-Match': f'"{old["revision"]}"'}, json={'names': {lang: 'Manual'}})
                    self.assertGreater(edited['revision'], old['revision'])
                    self.assertEqual(edited['names'][lang], 'Manual')
                finally:
                    release.set()
                ended = await wait_for_job(client, app, h, job['id'])
                self.assertEqual(ended['state'], 'succeeded')
                result, _ = await request(client, app, 'GET', '/jobs/' + job['id'] + '/result', headers=h)
                self.assertTrue(result['complete'])
                final, _ = await request(client, app, 'GET', url, headers=h)
                self.title = final['names'][lang]
                self.assertIn(self.title, ('Manual', 'Updated'))

    @unittest.expectedFailure
    async def test_OWN02_PR03_worker_preserves_committed_title(self):
        self.assertEqual(self.title, 'Manual')
