"""Temporary generation-7 workspaces. Every DBxx invariant belongs to PR02."""
import sqlite3
import tempfile
import unittest
from apps.local.workspace import Workspace


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = s = Workspace(root.name)
        self.addCleanup(s.close)
        self.assertEqual(s.one("PRAGMA foreign_keys")[0], 1)
        self.n, other = [s.create_notebook(k)["id"] for k in "AB"]
        with s.transaction():
            for key in "ab":
                s.run("INSERT INTO sources VALUES(?,?,?,'text','user','ready','en',NULL,?,1,'t')",
                      key, self.n, key, 'r'+key)
                s.run("INSERT INTO source_revisions VALUES(?,?,?,1,?,NULL,'v','text/plain',5,'t')",
                      'r'+key, self.n, key, 'a'*64)
            s.run("INSERT INTO chunks VALUES('k',?,'ra',0,'Alpha',?,0,5,'{}')", self.n, 'b'*64)
            s.run("INSERT INTO topics VALUES('t',?,'topic',NULL,'active',1)", self.n)
            for key in 'xyz':
                s.run("INSERT INTO concepts VALUES(?,?,'{}','mentioned_only','active',NULL,NULL,NULL,1)",
                      key, other if key == 'z' else self.n)
        self.assertFalse(s.all('PRAGMA foreign_key_check'))


class Integrity(WorkspaceCase):
    def setUp(self):
        super().setUp()
        s = self.store

        def attempt(table, values):
            values.setdefault('notebook_id', self.n)
            try:
                with s.transaction():
                    s.run(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join('?'*len(values))})",
                          *values.values())
            except sqlite3.IntegrityError as exc:
                if exc.sqlite_errorname not in ('SQLITE_CONSTRAINT_FOREIGNKEY', 'SQLITE_CONSTRAINT_NOTNULL'):
                    raise
                return False
            self.assertFalse(s.all('PRAGMA foreign_key_check'))
            if table == 'semantic_sources':
                bad = s.all("""SELECT ss.source_id FROM semantic_sources ss
                    LEFT JOIN source_revisions r ON r.id=ss.revision_id AND r.source_id=ss.source_id
                    WHERE r.id IS NULL""")
                self.assertEqual(len(bad), int(values['source_id'] != 'a' or values['revision_id'] != 'ra'))
            else:
                bad = s.all("""SELECT t.id FROM semantic_topic_links l JOIN topics t ON l.topic_id=t.id
                    JOIN concepts a ON a.id=l.first_id JOIN concepts b ON b.id=l.second_id
                    WHERE t.notebook_id<>a.notebook_id OR t.notebook_id<>b.notebook_id""")
                self.assertEqual(len(bad), int(values['second_id'] == 'z'))
            s.run('DELETE FROM '+table)
            return True

        def source(a, b):
            return attempt('semantic_sources', dict(source_id=a, revision_id=b, nodes_json='{}'))

        def link(second):
            return attempt('semantic_topic_links', dict(topic_id='t', first_id='x', second_id=second, state='suggested'))

        self.assertTrue(source('a', 'ra'))
        self.assertTrue(link('y'))
        self.assertFalse(source('a', 'missing'))
        self.mismatch = source('a', 'rb')
        self.cross = link('z')
        self.null = source(None, 'ra')
        self.assertFalse(attempt('semantic_sources', dict(notebook_id=None, source_id='a', revision_id='ra', nodes_json='{}')))
        self.assertFalse(source('a', None))
        self.assertFalse(link(None))
        self.assertFalse(link('zz'))
        self.assertFalse(source('missing', 'ra'))
        for field in ('notebook_id', 'topic_id', 'first_id', 'state'):
            values = dict(topic_id='t', first_id='x', second_id='y', state='suggested')
            values[field] = None
            self.assertFalse(attempt('semantic_topic_links', values))

    def test_notebook_mismatch_updates_and_cascades(self):
        s = self.store
        other = s.one("SELECT notebook_id FROM concepts WHERE id='z'")[0]
        s.run("INSERT INTO semantic_sources VALUES (?,'a','ra','{}')", self.n)
        s.run("INSERT INTO semantic_topic_links VALUES (?,'t','x','y','accepted')", self.n)
        for table in ('semantic_sources', 'semantic_topic_links'):
            for value in (other, None):
                with self.subTest(table=table, value=value), self.assertRaises(sqlite3.IntegrityError):
                    s.run(f"UPDATE {table} SET notebook_id=?", value)
        with self.assertRaises(sqlite3.IntegrityError):
            s.run("UPDATE semantic_sources SET revision_id='rb'")
        with self.assertRaises(sqlite3.IntegrityError):
            s.run("UPDATE semantic_topic_links SET second_id='z'")
        s.run("DELETE FROM concepts WHERE id='x'")
        self.assertFalse(s.all("SELECT * FROM semantic_topic_links"))
        with s.transaction():
            s.run("UPDATE sources SET status='processing',active_revision_id=NULL WHERE id='a'")
            s.run("DELETE FROM chunks WHERE id='k'")
            s.run("DELETE FROM source_revisions WHERE id='ra'")
        self.assertFalse(s.all("SELECT * FROM semantic_sources"))
        self.assertFalse(s.all('PRAGMA foreign_key_check'))

    def test_deferred_active_revision_rolls_back_at_commit(self):
        s = self.store
        reached_commit = False
        with self.assertRaises(sqlite3.IntegrityError) as error:
            with s.transaction():
                s.run("UPDATE sources SET active_revision_id='rb' WHERE id='a'")
                self.assertTrue(s.all('PRAGMA foreign_key_check'))
                reached_commit = True
        self.assertTrue(reached_commit)
        self.assertEqual(error.exception.sqlite_errorname, 'SQLITE_CONSTRAINT_FOREIGNKEY')
        self.assertEqual(s.one("SELECT active_revision_id FROM sources WHERE id='a'")[0], 'ra')
        self.assertFalse(s.all('PRAGMA foreign_key_check'))

    def test_name_edit_owner_is_mandatory_and_local(self):
        s = self.store
        for values in ((self.n, 'z', 'vi'), (None, 'x', 'en'), (self.n, None, 'en'), (self.n, 'x', None)):
            with self.subTest(values=values), self.assertRaises(sqlite3.IntegrityError):
                s.run('INSERT INTO concept_name_edits VALUES (?,?,?)', *values)
        s.run("INSERT INTO concept_name_edits VALUES (?,'x','vi')", self.n)
        s.run("DELETE FROM concepts WHERE id='x'")
        self.assertFalse(s.all('SELECT * FROM concept_name_edits'))

    def test_valid_and_missing_controls(self):
        self.assertEqual(self.store.one('SELECT max(version) FROM schema_migrations')[0], 7)

    def test_DB01_PR02_revision_belongs_to_source(self):
        self.assertFalse(self.mismatch)

    def test_DB02_PR02_topic_stays_in_notebook(self):
        self.assertFalse(self.cross)

    def test_DB03_PR02_source_required(self):
        self.assertFalse(self.null)
