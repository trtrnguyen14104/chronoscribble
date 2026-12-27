import os
import re
import sqlite3
import tempfile
from contextlib import closing
from functools import lru_cache

from .contracts import CONTRACTS, AppError, compact, new_id, read_contract, require, stamp


LEDGER = "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
OPTIONAL = {"model_connection", "model_usage", "analysis_links", "study_maps", "study_versions", "study_highlights"}
STUDY_TABLES = {"study_content", "study_claims", "study_chunks", "study_identity"}
USAGE_TABLES = {"jev_usage"}
SEMANTIC_TABLES = {"semantic_sources", "semantic_relations", "semantic_topic_links"}
CACHE_TABLES = {"semantic_embeddings"}
LATEST = 7
SCHEMA = "SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
SQL_TOKEN = re.compile(r"""'(?:''|[^'])*'|"(?:""|[^"])*"|\w+|[^\s]""")


def shape(db):
    return {name: tuple(SQL_TOKEN.findall(sql)) for name, sql in db.execute(SCHEMA)}


@lru_cache(maxsize=1)
def legacy_ownership():
    sql = (CONTRACTS / "semantic-ownership-v5.sql").read_text(encoding="utf-8")
    return {s.split()[2]: s.strip() for s in sql.split(";") if s.strip()}


@lru_cache(maxsize=1)
def extensions():
    sql = (CONTRACTS / "semantic-storage.sql").read_text(encoding="utf-8")
    return [*read_contract("schema-extensions.json"), *(
        {"name": statement.split()[2], "sql": statement.strip()}
        for statement in sql.split(";") if statement.strip()
    )]


@lru_cache(maxsize=1)
def known_schema():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript((CONTRACTS / "storage-v2.sql").read_text(encoding="utf-8"))
        for extension in extensions():
            db.execute(extension["sql"])
        db.execute(LEDGER)
        return shape(db)


def schema_generation(db, *, allow_missing_extensions=False):
    actual = shape(db)
    known = known_schema()
    missing = known.keys() - actual.keys()
    legacy = {name: tuple(SQL_TOKEN.findall(sql)) for name, sql in legacy_ownership().items()}
    old = {name for name, sql in legacy.items() if actual.get(name) == sql}
    require(all(name in old or sql == known.get(name) for name, sql in actual.items()), 422,
            "UNSUPPORTED_SCHEMA", "This workspace schema is unknown. Keep the original and open it with its previous version.")
    require(not old or old == legacy.keys() - missing, 422,
            "UNSUPPORTED_SCHEMA", "Semantic storage mixes incompatible generations.")
    if "schema_migrations" in actual:
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
        require(old == (legacy.keys() - missing if versions and versions[-1] < 6 else set()),
                422, "UNSUPPORTED_SCHEMA", "Semantic storage does not match the migration history.")
        if versions and versions[-1] < 7:
            require("concept_name_edits" in missing, 422, "UNSUPPORTED_SCHEMA",
                    "Name ownership does not match the migration history.")
            missing.remove("concept_name_edits")
        require((versions == [1] and missing <= STUDY_TABLES | USAGE_TABLES | SEMANTIC_TABLES | CACHE_TABLES)
                or (versions == [1, 2] and missing <= USAGE_TABLES | SEMANTIC_TABLES | CACHE_TABLES)
                or (versions == [1, 2, 3] and missing <= SEMANTIC_TABLES | CACHE_TABLES)
                or (versions == [1, 2, 3, 4] and missing <= CACHE_TABLES)
                or (versions == [1, 2, 3, 4, 5] and not missing)
                or (versions == [1, 2, 3, 4, 5, 6] and not missing)
                or (versions == list(range(1, LATEST + 1)) and not missing),
                422, "UNSUPPORTED_SCHEMA", "This workspace migration history is unsupported.")
        return versions[-1]
    optional = ({extension["name"] for extension in extensions()} if allow_missing_extensions
                else OPTIONAL | STUDY_TABLES | USAGE_TABLES | SEMANTIC_TABLES | CACHE_TABLES | {"concept_name_edits"})
    require(missing <= optional | {"schema_migrations"}, 422, "UNSUPPORTED_SCHEMA",
            "This workspace is missing required storage tables.")
    return 0


def snapshot_before_migration(database):
    snapshot = database.with_name(f"workspace.before-migration-{LATEST}-{new_id()}.sqlite")
    with tempfile.NamedTemporaryFile(dir=database.parent, delete=False) as file:
        pending = database.with_name(os.path.basename(file.name))
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(pending)) as target:
                source.backup(target)
                require(target.execute("PRAGMA quick_check").fetchone()[0] == "ok", 422,
                        "INVALID_DATABASE", "The workspace could not be backed up before migration.")
        with pending.open("r+b") as file:
            os.fsync(file.fileno())
        pending.replace(snapshot)
    finally:
        pending.unlink(missing_ok=True)


def validate_semantic_nodes(db, source=None):
    # JSON references cannot participate in the composite keys. Limit checks
    # on the publication path to the one source being written.
    scope = "ss.source_id=? AND" if source is not None else ""
    bad = db.execute(f"""
        SELECT ss.rowid FROM semantic_sources ss JOIN sources s ON s.id=ss.source_id
        WHERE {scope} (json_type(ss.nodes_json)<>'object' OR EXISTS (
            SELECT 1 FROM json_each(ss.nodes_json) n
            LEFT JOIN concepts c ON c.notebook_id=s.notebook_id
                AND c.id=CASE WHEN n.type='object' THEN json_extract(n.value,'$.id') END
            WHERE c.id IS NULL))
        LIMIT 1""", () if source is None else (source,)).fetchone()
    if bad:
        raise AppError(422, "INVALID_DATABASE",
                       f"semantic_sources row {bad[0]} has an invalid or out-of-notebook concept.")


def validate_ownership(db):
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    if "semantic_sources" in tables:
        bad = db.execute("""SELECT ss.rowid FROM semantic_sources ss
            LEFT JOIN sources s ON s.id=ss.source_id
            LEFT JOIN source_revisions r ON r.id=ss.revision_id AND r.source_id=ss.source_id
                AND r.notebook_id=s.notebook_id
            WHERE r.id IS NULL LIMIT 1""").fetchone()
        if bad:
            raise AppError(422, "INVALID_DATABASE",
                           f"semantic_sources row {bad[0]} has a missing source or mismatched revision.")
        validate_semantic_nodes(db)
    if "semantic_topic_links" in tables:
        bad = db.execute("""SELECT l.rowid FROM semantic_topic_links l
            LEFT JOIN topics t ON t.id=l.topic_id
            LEFT JOIN concepts a ON a.id=l.first_id AND a.notebook_id=t.notebook_id
            LEFT JOIN concepts b ON b.id=l.second_id AND b.notebook_id=t.notebook_id
            WHERE a.id IS NULL OR b.id IS NULL LIMIT 1""").fetchone()
        if bad:
            raise AppError(422, "INVALID_DATABASE",
                           f"semantic_topic_links row {bad[0]} has missing or out-of-notebook endpoints.")


def rebuild_ownership(db, table, ddl):
    # Both are leaf tables in the strictly recognized schema. No incoming
    # foreign key can be redirected to the temporary name.
    if table == "semantic_sources":
        columns = "source_id,revision_id,nodes_json"
        owner = "sources p ON p.id=x.source_id"
    else:
        columns = "topic_id,first_id,second_id,state"
        owner = "topics p ON p.id=x.topic_id"
    db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
    db.execute(ddl)
    db.execute(f"""INSERT INTO {table}(notebook_id,{columns})
                   SELECT p.notebook_id,{columns} FROM old_{table} x JOIN {owner}""")
    require(db.execute(f"SELECT count(*) FROM old_{table}").fetchone()[0]
            == db.execute(f"SELECT count(*) FROM {table}").fetchone()[0],
            422, "INVALID_DATABASE", "Semantic migration failed its row count check.")
    db.execute(f"DROP TABLE old_{table}")


def migrate(db, *, database=None):
    generation = schema_generation(db, allow_missing_extensions=True)
    if generation == LATEST:
        return
    require(db.in_transaction and db.execute("PRAGMA foreign_keys").fetchone()[0],
            422, "INVALID_DATABASE", "Migration requires a transaction with foreign keys enabled.")
    validate_ownership(db)
    if database:
        snapshot_before_migration(database)
    previous = shape(db)
    for extension in extensions():
        name = extension["name"]
        if name not in previous:
            db.execute(extension["sql"])
        elif name in legacy_ownership() and previous[name] != known_schema()[name]:
            rebuild_ownership(db, name, extension["sql"])
    if "concept_name_edits" not in previous:
        # Only an unambiguous, unchanged pending draft may still be renamed by AI.
        db.execute("""INSERT INTO concept_name_edits(notebook_id,concept_id,lang)
            SELECT c.notebook_id,c.id,n.key FROM concepts c JOIN json_each(c.names_json) n
            LEFT JOIN concept_contents cc ON cc.concept_id=c.id AND cc.lang=n.key
            WHERE n.key IN ('vi','en') AND c.status='active'
            GROUP BY c.id,n.key
            HAVING COUNT(cc.id)<>1 OR MAX(CASE WHEN cc.origin='extracted' AND cc.review_status='pending'
                         AND cc.name=n.value THEN 1 ELSE 0 END)=0""")
    require(not db.execute("PRAGMA foreign_key_check").fetchone(), 422,
            "INVALID_DATABASE", "The migrated workspace failed its foreign key check.")
    # Before migration 5 the default alias was implicit even for saved Jev keys.
    if generation < 5:
        db.execute("""INSERT OR IGNORE INTO app_meta(key,value)
                      SELECT 'classifier_connection',? FROM model_connection WHERE jev_key IS NOT NULL""",
                   (compact({"preset": "typesafe", "model": "jev-latest"}),))
    if generation:
        db.executemany("INSERT INTO schema_migrations VALUES (?,?)",
                       [(version, stamp()) for version in range(generation + 1, LATEST + 1)])
        return
    # Older builds required this setting to import. Ask for fresh permission to Analyze.
    db.execute("UPDATE model_connection SET auto_analyze=0")
    error = compact({"code": "ANALYSIS_RESTART_REQUIRED", "message": "Select Analyze to start a new analysis.",
                     "requestId": new_id(), "retryable": False})
    now = stamp()
    jobs = db.execute("SELECT id FROM jobs WHERE kind='extract' AND state IN ('queued','running','cancel_requested')").fetchall()
    for (job_id,) in jobs:
        db.execute("UPDATE jobs SET state='failed',error_json=?,lease_owner=NULL,lease_until=NULL,updated_at=? WHERE id=?",
                   (error, now, job_id))
        db.execute("INSERT INTO job_events SELECT ?,?,COALESCE(MAX(seq),0)+1,'job.failed',?,? FROM job_events WHERE job_id=?",
                   (new_id(), job_id, now, '{"stage":"failed"}', job_id))
    db.execute(LEDGER)
    db.executemany("INSERT INTO schema_migrations VALUES (?,?)",
                   [(version, now) for version in range(1, LATEST + 1)])

