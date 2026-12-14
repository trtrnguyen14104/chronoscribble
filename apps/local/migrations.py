import os
import re
import sqlite3
import tempfile
from contextlib import closing
from functools import lru_cache

from .contracts import CONTRACTS, compact, new_id, read_contract, require, stamp


LEDGER = "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
OPTIONAL = {"model_connection", "model_usage", "analysis_links", "study_maps", "study_versions", "study_highlights"}
STUDY_TABLES = {"study_content", "study_claims", "study_chunks", "study_identity"}
USAGE_TABLES = {"jev_usage"}
SEMANTIC_TABLES = {"semantic_sources", "semantic_relations", "semantic_topic_links"}
SCHEMA = "SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
SQL_TOKEN = re.compile(r"""'(?:''|[^'])*'|"(?:""|[^"])*"|\w+|[^\s]""")


def shape(db):
    return {name: tuple(SQL_TOKEN.findall(sql)) for name, sql in db.execute(SCHEMA)}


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
    require(all(sql == known.get(name) for name, sql in actual.items()), 422,
            "UNSUPPORTED_SCHEMA", "This workspace schema is unknown. Keep the original and open it with its previous version.")
    if "schema_migrations" in actual:
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
        require((versions == [1] and missing <= STUDY_TABLES | USAGE_TABLES | SEMANTIC_TABLES)
                or (versions == [1, 2] and missing <= USAGE_TABLES | SEMANTIC_TABLES)
                or (versions == [1, 2, 3] and missing <= SEMANTIC_TABLES)
                or (versions == [1, 2, 3, 4] and not missing),
                422, "UNSUPPORTED_SCHEMA", "This workspace migration history is unsupported.")
        return versions[-1]
    optional = ({extension["name"] for extension in extensions()} if allow_missing_extensions
                else OPTIONAL | STUDY_TABLES | USAGE_TABLES | SEMANTIC_TABLES)
    require(missing <= optional | {"schema_migrations"}, 422, "UNSUPPORTED_SCHEMA",
            "This workspace is missing required storage tables.")
    return 0


def snapshot_before_migration(database):
    snapshot = database.with_name(f"workspace.before-migration-1-{new_id()}.sqlite")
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


def migrate(db, *, database=None):
    generation = schema_generation(db, allow_missing_extensions=True)
    if generation == 4:
        return
    if database:
        snapshot_before_migration(database)
    for extension in extensions():
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (extension["name"],)).fetchone() is None:
            db.execute(extension["sql"])
    if generation:
        db.executemany("INSERT INTO schema_migrations VALUES (?,?)",
                       [(version, stamp()) for version in range(generation + 1, 5)])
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
    db.execute("INSERT INTO schema_migrations VALUES (1,?)", (now,))
    db.execute("INSERT INTO schema_migrations VALUES (2,?)", (now,))
    db.execute("INSERT INTO schema_migrations VALUES (3,?)", (now,))
    db.execute("INSERT INTO schema_migrations VALUES (4,?)", (now,))

