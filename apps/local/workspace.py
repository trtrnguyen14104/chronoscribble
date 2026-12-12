import ctypes
import json
import os
import sqlite3
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from .contracts import AppError, CONTRACTS, DEFAULTS, compact, new_id, require, stamp
from .migrations import migrate, schema_generation


def process_state(pid):
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False, None
        except PermissionError:
            pass
        return True, None

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ctypes.get_last_error() != 87, None
    try:
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        code = wintypes.DWORD()
        if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:
            return False, None
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        times = [wintypes.FILETIME() for _ in range(4)]
        if kernel.GetProcessTimes(handle, *(ctypes.byref(time) for time in times)):
            created = times[0]
            filetime = (created.dwHighDateTime << 32) | created.dwLowDateTime
            return True, str(filetime + 504_911_232_000_000_000)
        return True, None
    finally:
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle(handle)


class Workspace:
    def __init__(self, root, *, recover=True):
        self.root = Path(root).resolve()
        if recover:
            self.recover_restore()
        self.root.mkdir(parents=True, exist_ok=True)
        database = self.root / "workspace.sqlite"
        require(database.resolve() == database, 422, "INVALID_WORKSPACE", "Invalid workspace database path.")
        self.db = sqlite3.connect(database, isolation_level=None)
        self.closed = False
        self.db.row_factory = sqlite3.Row
        self.owner = compact({
            "pid": os.getpid(), "startedAt": process_state(os.getpid())[1], "nonce": new_id(),
        })
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA busy_timeout=5000")
            if self.one("SELECT 1 FROM sqlite_schema WHERE type='table'"):
                schema_generation(self.db, allow_missing_extensions=True)
                require(self.meta("schema_version") == "2", 422,
                        "UNSUPPORTED_SCHEMA", "Workspace schema is unsupported.")
            self.db.execute("PRAGMA journal_mode=WAL")
            with self.transaction():
                existing = self.initialize()
                self.acquire()
                migrate(self.db, database=database if existing else None)
                self.db.execute(
                    "INSERT OR IGNORE INTO model_connection "
                    "(id,provider,model,use_jev,auto_analyze,revision) VALUES (1,'openai','',0,0,1)"
                )
        except BaseException:
            self.db.close()
            self.closed = True
            raise

    @property
    def restore_journal(self):
        return self.root.with_name(f"{self.root.name}.restore-switch.json")

    def recover_restore(self):
        journal = self.restore_journal
        if not journal.exists():
            return
        try:
            record = json.loads(journal.read_text(encoding="utf-8"))
            backup = Path(record["rollback"])
            pid = record["pid"]
        except (ValueError, KeyError, TypeError):
            raise AppError(422, "INVALID_RESTORE_JOURNAL", "Restore recovery metadata is invalid.") from None
        require(backup.parent == self.root.parent and backup.resolve() == backup
                and backup.name.startswith(f"{self.root.name}.rollback-") and type(pid) is int and 0 < pid <= 0xffffffff,
                422, "INVALID_RESTORE_JOURNAL", "Restore recovery metadata is invalid.")
        require(not process_state(pid)[0], 409, "WORKSPACE_IN_USE", "Another process is switching this workspace.")
        if backup.exists():
            if self.root.exists():
                self.root.rename(self.root.with_name(f"{self.root.name}.interrupted-{new_id()}"))
            backup.rename(self.root)
        require(self.root.is_dir(), 422, "RESTORE_RECOVERY_REQUIRED", "Keep the rollback files and recover this workspace.")
        journal.unlink()

    def initialize(self):
        has_meta = self.one("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='app_meta'")
        if not has_meta:
            require(not self.one("SELECT 1 FROM sqlite_schema WHERE type='table'"), 422,
                    "UNSUPPORTED_SCHEMA", "Workspace schema is unsupported.")
            # executescript commits its caller's transaction, so execute complete statements in place.
            statement = ""
            for line in (CONTRACTS / "storage-v2.sql").read_text(encoding="utf-8").splitlines(True):
                statement += line
                if sqlite3.complete_statement(statement):
                    self.db.execute(statement)
                    statement = ""
            preferences = DEFAULTS["preferences"]
            self.db.execute(
                "INSERT INTO app_preferences VALUES (1,?,?,?,?,?,?,1)",
                (preferences["uiLang"], preferences["outputLang"], preferences["autoAnalyze"],
                 preferences["autoGroup"], preferences["autoCreateTopics"], preferences["allowInferred"]),
            )
            runtime = DEFAULTS["runtime"]
            self.db.execute(
                "INSERT INTO runtime_settings VALUES (1,?,?,?,NULL,?,?,0,1)",
                (runtime["provider"], runtime["endpoint"], runtime["model"],
                 runtime["contextTokens"], runtime["outputTokens"]),
            )
        require(self.meta("schema_version") == "2", 422,
                "UNSUPPORTED_SCHEMA", "Workspace schema is unsupported.")
        return bool(has_meta)

    def acquire(self):
        active = self.meta("active_service")
        if active is not None:
            try:
                owner = json.loads(active)
                pid = owner.get("pid") if isinstance(owner, dict) else None
            except ValueError:
                pid = None
            require(type(pid) is int and 0 < pid <= 0xffffffff, 422,
                    "INVALID_WORKSPACE", "Workspace ownership metadata is invalid.")
            alive, started = process_state(pid)
            if alive and (not started or not isinstance(owner.get("startedAt"), str)
                          or started == owner["startedAt"]):
                raise AppError(
                    409, "WORKSPACE_IN_USE",
                    f"This workspace is already open in another process (PID {pid}). Close it before relaunching.",
                )
        self.db.execute("INSERT OR REPLACE INTO app_meta VALUES ('active_service',?)", (self.owner,))

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        if self.closed:
            return
        try:
            self.db.execute("DELETE FROM app_meta WHERE key='active_service' AND value=?", (self.owner,))
        finally:
            self.db.close()
            self.closed = True

    def reopen(self):
        self.__init__(self.root, recover=False)

    def one(self, sql, *params):
        return self.db.execute(sql, params).fetchone()

    def all(self, sql, *params):
        return self.db.execute(sql, params).fetchall()

    def run(self, sql, *params):
        return self.db.execute(sql, params)

    def meta(self, key):
        row = self.one("SELECT value FROM app_meta WHERE key=?", key)
        return row["value"] if row else None

    def preferences(self):
        row = self.one("SELECT * FROM app_preferences WHERE id=1")
        return {
            "uiLang": row["ui_lang"], "outputLang": row["output_lang"],
            "autoAnalyze": bool(row["auto_analyze"]), "autoGroup": bool(row["auto_group"]),
            "autoCreateTopics": bool(row["auto_create_topics"]), "allowInferred": bool(row["allow_inferred"]),
            "revision": row["revision"],
        }

    def notebook(self, notebook_id):
        row = self.one("SELECT * FROM notebooks WHERE id=?", notebook_id)
        require(row, 404, "NOT_FOUND", "Notebook not found.")
        return {
            "id": row["id"], "name": row["name"], "graphRevision": row["graph_revision"],
            "revision": row["revision"], "createdAt": row["created_at"], "updatedAt": row["updated_at"],
            "automation": json.loads(row["automation_json"]),
        }

    def create_notebook(self, name):
        notebook_id, time = new_id(), stamp()
        preferences = self.preferences()
        automation = {key: preferences[key] for key in ("autoAnalyze", "autoGroup", "autoCreateTopics")}
        self.run("INSERT INTO notebooks VALUES (?,?,0,1,?,?,?)",
                 notebook_id, name.strip(), time, time, compact(automation))
        return self.notebook(notebook_id)

    def touch(self, notebook_id, semantic=False):
        self.run("UPDATE notebooks SET updated_at=?,graph_revision=graph_revision+?,revision=revision+1 WHERE id=?",
                 stamp(), int(semantic), notebook_id)
