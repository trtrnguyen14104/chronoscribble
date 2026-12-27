"""Generation 6 and 7 safety checks. SQLite and ZIP changes stay in temporary roots."""
import json
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

from apps.local import migrations, semantic_publication
from apps.local.backup import create_archive, write_zip
from apps.local.contracts import AppError, compact
from apps.local.restore import stage_archive
from apps.local.sources import sha256
from apps.local.workspace import Workspace
from test_semantic_integrity import WorkspaceCase


NODES = compact({"leader": {"kind": "idea", "id": "x", "ranges": [[0, 5]]}})


class CurrentOwnership(WorkspaceCase):
    def test_generation_six_backfills_only_ambiguous_or_edited_titles(self):
        s = self.store
        with s.transaction():
            s.run("DROP TABLE concept_name_edits")
            s.run("DELETE FROM schema_migrations WHERE version=7")
            s.run("UPDATE concepts SET names_json=? WHERE id='x'", compact({'vi':'Edited', 'en':'Draft'}))
            for lang in ('en', 'vi'):
                s.run("""INSERT INTO concept_contents VALUES (?,?,'x',?,'Draft','Text','explained',
                      'extracted','pending',NULL,NULL)""", lang, self.n, lang)
            s.run("UPDATE concepts SET names_json=? WHERE id='y'", compact({'en':'Unclear'}))
        self.assertEqual(migrations.schema_generation(s.db), 6)
        before_dump = list(s.db.iterdump())

        def fail_before_ledger():
            self.assertTrue(s.one("SELECT 1 FROM concept_name_edits WHERE concept_id='x' AND lang='vi'"))
            raise OSError("stop after backfill")

        with patch.object(migrations, "stamp", fail_before_ledger), self.assertRaisesRegex(OSError, "backfill"):
            with s.transaction():
                migrations.migrate(s.db)
        self.assertEqual(migrations.schema_generation(s.db), 6)
        self.assertEqual(list(s.db.iterdump()), before_dump)
        s.close()
        for _ in range(2):
            with closing(Workspace(s.root)) as upgraded:
                self.assertEqual(migrations.schema_generation(upgraded.db), 7)
                self.assertEqual([tuple(row) for row in upgraded.all(
                    "SELECT concept_id,lang FROM concept_name_edits ORDER BY concept_id")],
                    [('x', 'vi'), ('y', 'en')])
        snapshot, = s.root.glob("workspace.before-migration-7-*.sqlite")
        with closing(sqlite3.connect(snapshot)) as before:
            self.assertEqual(migrations.schema_generation(before), 6)

    def test_publication_rolls_back_foreign_concept_in_node_map(self):
        s = self.store
        s.run("INSERT INTO semantic_sources VALUES (?,'a','ra',?)", self.n, NODES)
        # Simulate a bad node ID returned at the persistence boundary.
        with patch.object(semantic_publication.study_extraction, "save_node", return_value=("z", "unused")):
            with self.assertRaisesRegex(AppError, "out-of-notebook concept"), s.transaction():
                semantic_publication.publish(SimpleNamespace(store=s), self.n,
                    dict(sourceId='a', revisionId='ra'), [dict(id='k', text='Alpha', source_start=0)],
                    {'u': dict(members=['u'], kind='idea')},
                    {'u': dict(title='Alpha', summary='Alpha', markdown='')},
                    {'u': dict(text='Alpha', context='', start=0, end=5, chunkId='k')},
                    [], 'en', None, False, [])
        self.assertEqual(s.one("SELECT nodes_json FROM semantic_sources")[0], NODES)
        self.assertFalse(s.all("SELECT * FROM evidence"))

    def test_backup_rejects_foreign_concept_hidden_in_json(self):
        s = self.store
        s.run("INSERT INTO semantic_sources VALUES (?,'a','ra',?)", self.n, compact({"u": {"id": "z"}}))
        self.assertFalse(s.all("PRAGMA foreign_key_check"))
        output = s.root / "invalid.zip"
        with self.assertRaisesRegex(AppError, "out-of-notebook concept"):
            create_archive(s.root, s.root, output)
        self.assertFalse(output.exists())


class Upgrade(WorkspaceCase):
    def setUp(self):
        super().setUp()
        s = self.store
        self.root = s.root
        self.path = self.root / "workspace.sqlite"
        with s.transaction():
            for table, ddl in migrations.legacy_ownership().items():
                s.run(f"DROP TABLE {table}")
                s.run(ddl)
            s.run("DROP TABLE concept_name_edits")
            s.run("DELETE FROM schema_migrations WHERE version>=6")
            s.run("INSERT INTO semantic_sources VALUES ('a','ra',?)", NODES)
            s.run("INSERT INTO semantic_topic_links VALUES ('t','x','y','accepted')")
            s.run("UPDATE source_revisions SET content_hash=?", sha256("Alpha"))
            s.run("UPDATE chunks SET text_hash=?", sha256("Alpha"))
            s.run("INSERT INTO source_texts VALUES ('ra','Alpha'),('rb','Alpha')")
            s.run("INSERT INTO semantic_embeddings VALUES ('ra',?,?,zeroblob(1536))", "a"*64, "b"*64)
        self.assertEqual(migrations.schema_generation(s.db), 5)
        s.close()

    def check_legacy(self, path):
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(migrations.schema_generation(db), 5)
            self.assertEqual(db.execute("SELECT * FROM semantic_sources").fetchall(), [('a', 'ra', NODES)])
            self.assertEqual(db.execute("SELECT * FROM semantic_topic_links").fetchall(),
                             [('t', 'x', 'y', 'accepted')])
            self.assertIsNone(db.execute("SELECT 1 FROM app_meta WHERE key='active_service'").fetchone())
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def check_upgraded(self, store, *, cached=True):
        self.assertEqual(migrations.schema_generation(store.db), 7)
        self.assertEqual(tuple(store.one("SELECT * FROM semantic_sources")), (self.n, 'a', 'ra', NODES))
        self.assertEqual(tuple(store.one("SELECT * FROM semantic_topic_links")), (self.n, 't', 'x', 'y', 'accepted'))
        self.assertEqual(store.one("SELECT count(*) FROM semantic_embeddings")[0], int(cached))
        self.assertFalse(store.all("PRAGMA foreign_key_check"))
        self.assertEqual(store.one("PRAGMA integrity_check")[0], "ok")

    def test_upgrade_snapshot_and_idempotent_reopen(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE model_connection SET jev_key=?", (b'fixture',))
        for _ in range(2):
            with closing(Workspace(self.root)) as s:
                self.check_upgraded(s)
                self.assertIsNone(s.meta("classifier_connection"))
        before, = self.root.glob("workspace.before-migration-7-*.sqlite")
        self.check_legacy(before)

    def test_invalid_legacy_ownership_is_rejected_without_changes(self):
        for change in (
            "UPDATE semantic_sources SET revision_id='rb'",
            "UPDATE semantic_sources SET source_id=NULL",
            "UPDATE semantic_topic_links SET second_id='z'",
            """UPDATE semantic_sources SET nodes_json='{"leader":{"id":"z"}}'""",
            """UPDATE semantic_sources SET nodes_json='{"leader":{"id":"missing"}}'""",
        ):
            with self.subTest(change=change):
                with closing(sqlite3.connect(self.path)) as db:
                    db.execute("PRAGMA foreign_keys=ON")
                    db.execute(change)
                    db.commit()
                    self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                    before = list(db.iterdump())
                with self.assertRaises(AppError) as error:
                    Workspace(self.root)
                self.assertEqual(error.exception.code, "INVALID_DATABASE")
                self.assertIn("row 1", str(error.exception))
                with closing(sqlite3.connect(self.path)) as db, db:
                    self.assertEqual(list(db.iterdump()), before)
                    db.execute("UPDATE semantic_sources SET source_id='a',revision_id='ra',nodes_json=?", (NODES,))
                    db.execute("UPDATE semantic_topic_links SET second_id='y'")

    def test_generation_and_ddl_must_agree(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO schema_migrations VALUES (6,'t')")
            with self.assertRaises(AppError) as error:
                migrations.schema_generation(db)
            self.assertEqual(error.exception.code, "UNSUPPORTED_SCHEMA")
            db.execute("DELETE FROM schema_migrations WHERE version=6")
            db.execute("DROP TABLE semantic_topic_links")
            db.execute(next(e['sql'] for e in migrations.extensions() if e['name'] == 'semantic_topic_links'))
            with self.assertRaises(AppError) as error:
                migrations.schema_generation(db)
            self.assertEqual(error.exception.code, "UNSUPPORTED_SCHEMA")

    def test_failure_after_rebuild_rolls_back_ddl_and_data(self):
        real = migrations.rebuild_ownership

        def fail(db, table, ddl):
            real(db, table, ddl)
            if table == 'semantic_topic_links':
                raise OSError("simulated migration write failure")

        with patch.object(migrations, 'rebuild_ownership', fail), self.assertRaisesRegex(OSError, "simulated"):
            Workspace(self.root)
        self.check_legacy(self.path)
        with closing(Workspace(self.root)) as s:
            self.check_upgraded(s)

    def test_process_exit_between_tables_recovers_on_reopen(self):
        # Terminate only the disposable child. No exception handlers or rollback run.
        script = """
import os, sys
from apps.local import migrations
from apps.local.workspace import Workspace
real = migrations.rebuild_ownership
def interrupt(db, table, ddl):
    real(db, table, ddl)
    if table == 'semantic_sources' and db.in_transaction:
        os._exit(73)
migrations.rebuild_ownership = interrupt
Workspace(sys.argv[1])
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, str(self.root)], timeout=30)
        self.assertEqual(result.returncode, 73)
        self.check_legacy(self.path)
        with closing(Workspace(self.root)) as s:
            self.check_upgraded(s)

    def test_stage_legacy_then_current_portable_backup(self):
        original = self.root
        for generation in (5, 7):
            archive = self.root / f"backup-{generation}.zip"
            stage = self.root / f"stage-{generation}"
            stage.mkdir()
            create_archive(original, self.root, archive)
            stage_archive(archive, stage)
            with closing(Workspace(stage)) as restored:
                self.check_upgraded(restored, cached=False)
                if generation == 5:
                    restored.run("INSERT INTO concept_name_edits VALUES (?,'x','vi')", self.n)
                else:
                    self.assertTrue(restored.one("SELECT 1 FROM concept_name_edits WHERE concept_id='x' AND lang='vi'"))
            self.assertFalse(list(stage.glob("workspace.before-migration-*.sqlite")))
            original = stage
        self.check_legacy(self.path)

    def test_legacy_zip_with_valid_hashes_but_invalid_links_is_rejected(self):
        archive = self.root / "backup.zip"
        create_archive(self.root, self.root, archive)
        with zipfile.ZipFile(archive) as z:
            entries = {name: z.read(name) for name in z.namelist()}
        manifest = json.loads(entries.pop("manifest.json"))
        path = self.root / "copy.sqlite"
        path.write_bytes(entries["workspace.sqlite"])
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE semantic_topic_links SET second_id='z'")
        data = entries["workspace.sqlite"] = path.read_bytes()
        item = next(row for row in manifest["files"] if row["path"] == "workspace.sqlite")
        item.update(sha256=sha256(data), byteSize=len(data))
        invalid = self.root / "invalid.zip"
        write_zip(invalid, [("manifest.json", compact(manifest).encode()), *entries.items()])
        stage = self.root / "stage"
        stage.mkdir()
        with self.assertRaises(AppError) as error:
            stage_archive(invalid, stage)
        self.assertEqual(error.exception.code, "INVALID_DATABASE")
        self.assertIn("semantic_topic_links", str(error.exception))
        self.check_legacy(self.path)
