import asyncio
import hashlib
import re
import sqlite3
import struct
import tempfile
import zlib
from contextlib import closing
from pathlib import Path

from aiohttp import web

from .contracts import CONTRACTS, DEFAULTS, AppError, Reply, compact, new_id, renderer_font, require, stamp
from .migrations import validate_ownership
from .sources import finish_file_work, sha256

LIMITS = DEFAULTS["portableBackup"]
ASSETS = {f"fonts/{subset}-400.woff2": "font" for subset in ("latin", "latin-ext", "vietnamese")}
ASSETS["templates/render-v1.json"] = "template"


def asset_path(name):
    return CONTRACTS / "render-v1.json" if ASSETS[name] == "template" else renderer_font(name)


def write_zip(path, files):
    directory = []
    with path.open("xb") as archive:
        for name, data in files:
            name = name.encode("ascii")
            offset, size, checksum = archive.tell(), len(data), zlib.crc32(data)
            archive.write(struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0x800, 0, 0, 0,
                                      checksum, size, size, len(name), 0))
            archive.write(name)
            archive.write(data)
            directory.append(struct.pack(
                "<I6H3I5H2I", 0x02014B50, 20, 20, 0x800, 0, 0, 0,
                checksum, size, size, len(name), 0, 0, 0, 0, 0, offset,
            ) + name)
        central_offset = archive.tell()
        for entry in directory:
            archive.write(entry)
        central_size = archive.tell() - central_offset
        archive.write(struct.pack("<I4H2IH", 0x06054B50, 0, 0, len(directory), len(directory),
                                  central_size, central_offset, 0))


def snapshot(root, target):
    source_path = (root / "workspace.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source_path, uri=True)) as source:
        with closing(sqlite3.connect(target)) as copy:
            source.backup(copy)
            require(not copy.execute("PRAGMA foreign_key_check").fetchone(), 422,
                    "INVALID_DATABASE", "The workspace snapshot failed its foreign key check.")
            validate_ownership(copy)
            if copy.execute("SELECT 1 FROM sqlite_schema WHERE name='semantic_embeddings'").fetchone():
                copy.execute("DELETE FROM semantic_embeddings")
            copy.executescript("""
                DELETE FROM app_meta WHERE key IN ('active_service','model_verified_revision','classifier_verified_revision',
                                                   'classifier_connection','model_auto_import_revision');
                DELETE FROM app_meta WHERE key GLOB 'pending_delete/*';
                DELETE FROM idempotency_receipts;
                DELETE FROM managed_artifacts;
                DELETE FROM restore_stages;
                UPDATE uploads SET status='canceled' WHERE status IN ('pending','uploaded');
                DELETE FROM model_connection WHERE provider<>'openai_compatible';
                UPDATE model_connection SET api_key=NULL,jev_key=NULL,use_jev=0,auto_analyze=0,
                    allow_insecure=0,schema_support='unknown';
                UPDATE study_maps SET auto_update=0,manual_request=0,state='idle',error=NULL;
                UPDATE jobs SET state='canceled',result_json=NULL,lease_owner=NULL,lease_until=NULL
                    WHERE state IN ('queued','running','cancel_requested') AND kind='extract';
            """)
            error = compact({"code": "DERIVED_RESULT_EXCLUDED", "message": "Run this operation again in the restored workspace.",
                             "requestId": new_id(), "retryable": True})
            copy.execute("UPDATE jobs SET state='failed',input_json='{}',input_hash=?,result_json=NULL,error_json=? "
                         "WHERE kind IN ('backup','restore_validate','restore_apply')", (sha256("{}"), error))
            copy.commit()
            copy.execute("VACUUM")
            blobs = copy.execute("SELECT DISTINCT b.hash,b.byte_size FROM blobs b "
                                 "JOIN source_revisions r ON r.blob_hash=b.hash ORDER BY b.hash").fetchall()
            return blobs, copy.execute("SELECT COUNT(*) FROM notebooks").fetchone()[0], copy.execute("SELECT COUNT(*) FROM sources").fetchone()[0]


def create_archive(root, staging, output):
    with tempfile.TemporaryDirectory(dir=staging) as stage:
        database = Path(stage) / "workspace.sqlite"
        blobs, notebook_count, source_count = snapshot(root, database)
        files = [("workspace.sqlite", "database", database, database.stat().st_size)]
        blob_dir = root / "blobs"
        require(not blobs or blob_dir.resolve() == blob_dir, 422, "INVALID_WORKSPACE", "Invalid blob directory.")
        for digest, size in blobs:
            require(re.fullmatch(r"[a-f0-9]{64}", digest), 422, "INVALID_WORKSPACE", "A blob hash is invalid.")
            path = blob_dir / digest
            require(path.resolve() == path and path.is_file() and path.stat().st_size == size, 422,
                    "BLOB_CORRUPT", "A referenced source blob is missing or corrupt.")
            files.append((f"blobs/{digest}", "blob", path, size))
        for name, kind in ASSETS.items():
            path = asset_path(name)
            files.append((name, kind, path, path.stat().st_size))
        require(sum(file[3] for file in files) < LIMITS["maxArchiveBytes"] - LIMITS["exportHeadroomBytes"]
                and len(files) + 1 <= LIMITS["maxEntries"], 413,
                "BACKUP_TOO_LARGE", "This prototype supports full backups up to 256 MiB.")
        manifest = {"schemaVersion": 2, "appVersion": "0.1.0", "createdAt": stamp(),
                    "notebookCount": notebook_count, "sourceCount": source_count, "files": []}
        contents = []
        for name, kind, path, size in files:
            with path.open("rb") as file:
                data = file.read(size + 1)
            digest = sha256(data)
            require(len(data) == size and (kind != "blob" or name.removeprefix("blobs/") == digest),
                    422, "BLOB_CORRUPT", "A referenced source blob is missing or corrupt.")
            manifest["files"].append({"path": name, "sha256": digest, "byteSize": size, "kind": kind})
            contents.append((name, data))
        encoded = compact(manifest).encode("utf-8")
        require(len(encoded) <= 1_000_000, 413, "BACKUP_TOO_LARGE", "The backup manifest is too large.")
        write_zip(output, [("manifest.json", encoded), *contents])


class BackupRoutes:
    def __init__(self, app):
        self.app = app
        self.store = app.store

    async def download(self, _, params, *_args):
        artifact_id = params["artifactId"]
        path = self.app.sources.managed_dir("artifacts") / artifact_id
        row = self.store.one("SELECT media_type FROM managed_artifacts WHERE id=?", artifact_id)
        require(row and path.resolve() == path and path.is_file(), 404, "NOT_FOUND", "Artifact is unavailable.")
        suffix = {"image/png": "png", "image/svg+xml": "svg", "application/zip": "zip"}[row["media_type"]]
        return web.FileResponse(path, headers={
            "Content-Type": row["media_type"], "Content-Disposition": f'attachment; filename="chronoscribble.{suffix}"',
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; font-src data:; sandbox",
        })

    async def create(self, request, _, __, operation, request_hash):
        path, key = request.rel_url.raw_path, request.headers.get("Idempotency-Key")
        previous = self.app.receipt(request, path, key, request_hash) if key else None
        if previous:
            return self.app.response(previous, revision=False)
        require(self.app.active_writes == 1 and not self.app.extraction.active_job, 409, "WORKSPACE_BUSY",
                "Wait for active operations to finish before backup or restore.")
        output = self.app.sources.managed_dir("artifacts") / new_id()
        job = None
        complete = False
        self.app.maintenance = True
        try:
            with self.store.transaction():
                job = self.app.sources.new_job("backup", None, {"includeRawSources": True})
            staging = self.app.sources.managed_dir("staging")
            await finish_file_work(create_archive, self.store.root, staging, output)
            with output.open("rb") as archive:
                digest = hashlib.file_digest(archive, "sha256").hexdigest()
            artifact = {"id": output.name, "mediaType": "application/zip", "byteSize": output.stat().st_size,
                        "sha256": digest, "createdAt": stamp()}
            with self.store.transaction():
                self.store.run("INSERT INTO managed_artifacts VALUES (?,?,?,?,?,?,NULL)", output.name, job,
                               artifact["mediaType"], artifact["byteSize"], digest, artifact["createdAt"])
                self.app.sources.finish_job(job, {"kind": "artifact", "artifact": artifact})
                response = self.app.finish(operation, request, path, key, request_hash,
                                           Reply(self.app.sources.job(job), 202))
            complete = True
            return response
        except (Exception, asyncio.CancelledError) as error:
            if job:
                info = {"code": error.code if isinstance(error, AppError) else "PORTABILITY_FAILED",
                        "message": "The operation failed. Your previous workspace has been kept.",
                        "requestId": new_id(), "retryable": True}
                self.store.run("UPDATE jobs SET state='failed',error_json=?,updated_at=? WHERE id=?",
                               compact(info), stamp(), job)
            raise
        finally:
            self.app.maintenance = False
            if not complete:
                output.unlink(missing_ok=True)
