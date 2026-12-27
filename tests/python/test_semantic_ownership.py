"""Deterministic interleaving at the real write boundary, with synthetic data and a loopback provider."""
import asyncio
import tempfile
from aiohttp import ClientSession
from provider_fixture import serve
from test_analysis import add_source, analyze, consent, provider, wait_for_job
from test_local_backend import authenticate, request
import json
import unittest
from types import SimpleNamespace
from apps.local import study_extraction as study, semantic_publication
from apps.local.contracts import AppError
from apps.local.diagrams import Diagrams
from apps.local.graph import concept_hierarchy
from apps.local.notebook_content import NotebookContent
from apps.local.extraction import Extraction
from test_semantic_integrity import WorkspaceCase


class NodeCase(WorkspaceCase):
    def publish(self, name, lang='en'):
        node = dict(name=name, definition=name, md=name, kind='concept', anchors=[(0,5,'Alpha')])
        return study.save_node(self.store, self.n, 'k', node, lang, 2, 'semantic:a:ra:idea', semantic=True)

    def edit(self, revision=None, **fields):
        request = SimpleNamespace(headers={'If-Match': f'"{revision or self.current()[1]}"'})
        with self.store.transaction():
            return self.api.update_concept(request, dict(notebookId=self.n, conceptId=self.key), fields)

    def current(self):
        return self.store.one('SELECT names_json,revision,user_note FROM concepts WHERE id=?', self.key)

    def rename(self):
        self.store.run('UPDATE concepts SET names_json=?,revision=revision+1 WHERE id=?',
                       json.dumps({'en':'Manual'}), self.key)

    def setUp(self):
        super().setUp()
        self.key, self.content = self.publish('First')
        self.api = NotebookContent(SimpleNamespace(store=self.store))
        self.assertEqual(json.loads(self.current()[0])['en'], 'First')


class Ownership(NodeCase):
    def test_only_changed_translations_are_protected_including_removal(self):
        self.publish('Ban đầu', 'vi')
        self.edit(names={'vi': 'Tên riêng', 'en': 'First'})
        self.publish('Updated')
        self.publish('Gợi ý', 'vi')
        self.assertEqual(json.loads(self.current()[0]), {'vi': 'Tên riêng', 'en': 'Updated'})
        self.edit(names={'en': 'Updated'})
        self.publish('Gợi ý mới', 'vi')
        self.assertEqual(json.loads(self.current()[0]), {'en': 'Updated'})

    def test_note_and_summary_do_not_lock_an_untouched_title(self):
        result = self.edit(names={'en': 'First'}, userNote='mine', summary='manual', summaryLang='en')
        _, new = self.publish('Updated')
        study.clear_obsolete(self.store, self.n, 'k', {new}, set())
        final = self.api.concept(self.n, self.key)
        self.assertEqual(final['names']['en'], 'Updated')
        self.assertEqual(final['userNote'], 'mine')
        self.assertEqual(result['preferredContentId'], final['preferredContentId'])
        self.assertEqual(final['contents'][0]['summary'], 'manual')
        manual = final['contents'][0]
        self.assertEqual((manual['origin'], manual['reviewStatus'], manual['verificationStatus'],
                          manual['lifecycleStatus']), ('user', 'accepted', 'unverified', 'active'))

    def test_stale_patch_has_no_ownership_side_effect(self):
        revision = self.current()[1]
        self.edit(userNote='latest')
        with self.assertRaises(AppError) as failure:
            self.edit(revision, names={'en': 'stale'}, userNote='lost')
        self.assertEqual(failure.exception.code, 'STALE_VERSION')
        self.assertFalse(self.store.all('SELECT * FROM concept_name_edits'))
        self.publish('Updated')
        self.assertEqual(json.loads(self.current()[0]), {'en': 'Updated'})
        self.assertEqual(self.current()[2], 'latest')

    def test_last_draft_cleanup_keeps_only_edited_concepts(self):
        self.edit(names={'en': 'Keep'})
        node = dict(name='Ghost', definition='Draft', md='Draft', kind='concept', anchors=[(0,5,'Alpha')])
        other, _ = study.save_node(self.store, self.n, 'k', node, 'en', 2, 'other', semantic=True)
        study.clear_obsolete(self.store, self.n, 'k', set(), set())
        self.assertEqual(self.api.concept(self.n, self.key)['names'], {'en': 'Keep'})
        self.assertEqual(self.store.one('SELECT status FROM concepts WHERE id=?', other)[0], 'deleted')

    def test_changed_concept_set_aborts_publication(self):
        s = self.store
        s.run("INSERT INTO semantic_sources VALUES (?,'a','ra',?)", self.n, json.dumps({'u': {'id': self.key}}))
        base = semantic_publication.concept_snapshot(s, self.n, 'a')
        self.assertIn(self.key, base)
        s.run("UPDATE semantic_sources SET nodes_json='{}'")
        with self.assertRaises(AppError) as error, s.transaction():
            semantic_publication.reconcile_edits(s, self.n, 'a', base)
        self.assertEqual(error.exception.code, 'ANALYSIS_RESTART_REQUIRED')

    def test_cleanup_keeps_reviewed_claims_until_explicit_source_deletion(self):
        s = self.store
        evidence = s.one('SELECT id FROM evidence')[0]
        for status, edge in [('accepted', 'causes'), ('rejected', 'related')]:
            claim = study.save_edge(s, self.n, 'k', self.key, 'x', edge, evidence=[evidence], structural=False)
            s.run("UPDATE relation_claims SET review_status=?,reviewer='local_owner',reviewed_at='t' WHERE id=?",
                  status, claim)
            study.clear_obsolete(s, self.n, 'k', {self.content}, set())
            self.assertEqual(s.one('SELECT review_status FROM relation_claims WHERE id=?', claim)[0], status)
            self.assertEqual(study.save_edge(s, self.n, 'k', self.key, 'x', edge,
                                             evidence=[evidence], structural=False), claim)
            study.remove_claims(s, [claim], deleting_source=True)
            self.assertFalse(s.one('SELECT id FROM relation_claims WHERE id=?', claim))

    def test_identical_rejected_draft_does_not_reappear_as_pending(self):
        self.store.run("UPDATE concept_contents SET review_status='rejected',reviewer='local_owner',reviewed_at='t'")
        self.assertEqual(self.publish('First'), (self.key, self.content))
        self.assertFalse(self.store.all("SELECT id FROM concept_contents WHERE review_status='pending'"))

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

    def test_OWN03_PR03_accepted_content_survives_cleanup(self):
        self.assertTrue(self.kept)

    def test_replaced_source_preserves_review_and_marks_old_citations(self):
        def accepted():
            return next(item for item in self.api.concept(self.n, self.key)['contents']
                        if item['id'] == self.content)

        original = accepted()
        self.assertTrue(original['evidenceIds'])
        self.assertNotIn('needsSourceReview', original)
        self.edit(names={'en': 'Mine'})
        view = Diagrams(SimpleNamespace(store=self.store, content=self.api))
        scope = dict(kind='selection', conceptIds=[self.key], relationIds=[])
        nodes, _, revisions, _ = view.projection(self.n, scope, 'en')
        self.assertEqual((nodes[0]['label'], nodes[0]['summary'], revisions), ('Mine', 'First', ['ra']))
        claim = study.save_edge(self.store, self.n, 'k', self.key, 'x', 'includes',
                                evidence=original['evidenceIds'])
        self.store.run("UPDATE relation_claims SET review_status='accepted',reviewer='local_owner',reviewed_at='t'")
        self.assertEqual(len(concept_hierarchy(self.store, self.n)[2]), 1)
        with self.store.transaction():
            self.store.run("INSERT INTO source_revisions VALUES('ra2',?,'a',2,?,NULL,'v','text/plain',5,'t')",
                           self.n, 'c'*64)
            self.store.run("UPDATE sources SET active_revision_id='ra2' WHERE id='a'")
            Extraction.detach_revision(SimpleNamespace(store=self.store), self.n, 'ra')
        self.assertEqual(original['lifecycleStatus'], 'active')
        self.assertEqual(original['verificationStatus'], 'unverified')
        self.assertEqual(accepted(), {**original, 'needsSourceReview': True, 'lifecycleStatus': 'superseded'})
        relation = self.api.relation_view(self.n, self.store.one("SELECT * FROM relations"))["claims"][0]
        self.assertEqual((relation["origin"], relation["reviewStatus"], relation["verificationStatus"],
                          relation["lifecycleStatus"]), ("stated", "accepted", "unverified", "superseded"))
        nodes, _, revisions, _ = view.projection(self.n, scope, 'en')
        self.assertEqual((nodes[0]['label'], nodes[0]['summary'], revisions), ('Mine', '', []))
        self.assertTrue(self.store.one('SELECT id FROM relation_claims WHERE id=?', claim))
        self.assertFalse(concept_hierarchy(self.store, self.n)[2])
        self.assertFalse(self.store.all('PRAGMA foreign_key_check'))


class WorkerEdit(unittest.IsolatedAsyncioTestCase):
    """Pause only the loopback writer, then commit a real HTTP edit before publication."""

    async def run_interleaved(self, *, with_summary=False):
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
                    if with_summary:
                        edited, _ = await request(client, app, 'PATCH', url,
                            headers={**h, 'If-Match': f'"{edited["revision"]}"'},
                            json={'summary': 'My summary', 'summaryLang': lang, 'userNote': 'My note'})
                finally:
                    release.set()
                ended = await wait_for_job(client, app, h, job['id'])
                self.assertEqual(ended['state'], 'succeeded')
                result, _ = await request(client, app, 'GET', '/jobs/' + job['id'] + '/result', headers=h)
                self.assertTrue(result['complete'])
                final, _ = await request(client, app, 'GET', url, headers=h)
                self.assertEqual(final['names'][lang], 'Manual')
                if with_summary:
                    self.assertEqual(final['userNote'], 'My note')
                    self.assertEqual(final['preferredContentId'], edited['preferredContentId'])
                    self.assertEqual(final['contents'][0]['summary'], 'My summary')
                self.assertGreater(final['revision'], edited['revision'])
                self.assertIn('Updated', [item['name'] for item in final['contents']])

    async def test_OWN02_PR03_worker_preserves_committed_title(self):
        await self.run_interleaved()

    async def test_worker_preserves_multiple_commits_during_writing(self):
        await self.run_interleaved(with_summary=True)
