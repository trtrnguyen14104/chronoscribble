import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path

from markdown_it import MarkdownIt

from .backup import ASSETS, LIMITS, asset_path
from .contracts import Api, AppError, Reply, compact, new_id, read_contract, require, stamp
from .migrations import SCHEMA, migrate, schema_generation, validate_ownership
from .model_settings import endpoint
from .sources import finish_file_work, sha256

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def markdown_text(source):
    renderer = MarkdownIt("commonmark")
    renderer.add_render_rule("html_block", lambda *_: "")
    renderer.add_render_rule("html_inline", lambda *_: "")
    plain = PlainText()
    plain.feed(renderer.render(source).removesuffix("\n"))
    plain.close()
    return "".join(plain.parts)


def check_study(db, api, names):
    studies = {"study_maps", "study_versions", "study_highlights"}
    if not studies.intersection(names):
        return
    require(studies.issubset(names) and not db.execute(
        "SELECT 1 FROM study_maps WHERE auto_update<>0 OR manual_request<>0 OR state<>'idle' OR current_id IS NULL"
    ).fetchone(), 422, "INVALID_BACKUP", "Study maps cannot contain active automatic work.")
    blocks = {}
    for row in db.execute("SELECT v.id,v.topic_id,v.scene,m.notebook_id FROM study_versions v JOIN study_maps m ON m.topic_id=v.topic_id"):
        topic, notebook = row["topic_id"], row["notebook_id"]
        scene = json.loads(row["scene"])
        invalid = "A saved study map has an invalid scene."
        require(api.validates({"$ref": "study.schema.json#/$defs/StudyScene"}, scene), 422,
                "INVALID_STUDY_MAP", invalid)
        branches = {branch["id"]: branch for branch in scene["branches"]}
        boxes = set(branches) | {shape["id"] for shape in scene["shapes"]}
        groups = {group["id"] for group in scene["groups"]}
        all_ids = boxes | groups | {link["id"] for link in scene["links"]}
        require(len(all_ids) == sum(len(scene[key]) for key in ("branches", "shapes", "groups", "links"))
                and branches.get(topic, {}).get("kind") == "root", 422, "INVALID_STUDY_MAP", invalid)
        for branch_id, branch in branches.items():
            parent_id = branch["parentId"]
            require(branch["label"].strip() and (parent_id is None if branch_id == topic else
                    branch["kind"] != "root" and parent_id), 422, "INVALID_STUDY_MAP", invalid)
            seen = {branch_id}
            while parent_id:
                parent = branches.get(parent_id)
                require(parent and parent["kind"] != "concept" and parent_id not in seen and len(seen) <= 10,
                        422, "INVALID_STUDY_MAP", invalid)
                seen.add(parent_id)
                parent_id = parent["parentId"]
            for block in branch["blocks"]:
                blocks.setdefault((notebook, topic, row["id"], branch_id, block["id"]), block["text"])
                for anchor in block["sources"]:
                    chunk = db.execute("""
                        SELECT c.text FROM chunks c JOIN source_revisions r ON r.id=c.source_revision_id
                        WHERE c.notebook_id=? AND c.id=? AND r.id=? AND r.source_id=?
                    """, (notebook, anchor["chunkId"], anchor["sourceRevisionId"], anchor["sourceId"])).fetchone()
                    require(chunk and anchor["start"] < anchor["end"] <= len(chunk["text"]), 422,
                            "INVALID_STUDY_MAP", "A saved study map points to an invalid source range.")
        require(all(group["branchId"] in branches and group["label"].strip() for group in scene["groups"])
                and all(not shape.get("groupId") or shape["groupId"] in groups for shape in scene["shapes"])
                and all(link["from"] != link["to"] and {link["from"], link["to"]} <= boxes for link in scene["links"]),
                422, "INVALID_STUDY_MAP", invalid)
    for row in db.execute("SELECT * FROM study_highlights"):
        target = json.loads(row["target"])
        notebook = row["notebook_id"]
        require(api.validates({"$ref": "study.schema.json#/$defs/StudyTarget"}, target), 422,
                "INVALID_STUDY_HIGHLIGHT", "A saved highlight has an invalid target.")
        kind = target["kind"]
        if kind == "source":
            key = target["sourceRevisionId"]
            content = db.execute("""
                SELECT t.text FROM source_texts t JOIN source_revisions r ON r.id=t.revision_id
                WHERE r.notebook_id=? AND r.id=?
            """, (notebook, key)).fetchone()
            text = content[0] if content else None
        elif kind == "concept":
            concept, content_id = target["conceptId"], target.get("contentId")
            key = f"concept:{concept}:{content_id or 'note'}"
            if content_id:
                content = db.execute("""
                    SELECT p.summary FROM concept_contents p JOIN concepts c
                    ON c.notebook_id=p.notebook_id AND c.id=p.concept_id WHERE c.notebook_id=? AND c.id=?
                    AND p.id=? AND c.status='active' AND p.review_status<>'rejected'
                """, (notebook, concept, content_id)).fetchone()
            else:
                content = db.execute("SELECT user_note FROM concepts WHERE notebook_id=? AND id=? AND status='active'",
                                     (notebook, concept)).fetchone()
            text = markdown_text(content[0] or "") if content else None
        else:
            topic, branch, block = (target[name] for name in ("topicId", "branchId", "blockId"))
            key = f"{topic}:{branch}:{block}"
            text = blocks.get((notebook, topic, target["versionId"], branch, block))
        same_text = text is not None and sha256(text) == row["anchor_hash"]
        require(key == row["target_key"] and re.fullmatch(r"[0-9a-f]{64}", row["anchor_hash"] or "")
                and len(row["quote"]) == row["end"] - row["start"] <= 300
                and ((same_text and text[row["start"]:row["end"]] == row["quote"]) or (kind == "concept" and not same_text)),
                422, "INVALID_STUDY_HIGHLIGHT", "A saved highlight does not match its passage.")


def validate_database(path, manifest, api):
    entries = {row["path"]: row for row in manifest["files"]}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        schema_generation(db)
        tables = {row["name"] for row in db.execute(SCHEMA)}
        if "semantic_embeddings" in tables:
            require(not db.execute("SELECT 1 FROM semantic_embeddings LIMIT 1").fetchone(), 422,
                    "INVALID_BACKUP", "Portable backups cannot contain cached embeddings.")
        version = db.execute("SELECT value FROM app_meta WHERE key='schema_version'").fetchone()
        require(version and version[0] == "2" and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                and not db.execute("PRAGMA foreign_key_check").fetchone(), 422,
                "INVALID_DATABASE", "Backup database integrity or foreign keys failed.")
        validate_ownership(db)
        require(not db.execute("SELECT 1 FROM app_meta WHERE key IN "
                               "('active_service','model_verified_revision','classifier_verified_revision',"
                               "'classifier_connection','model_auto_import_revision') "
                               "OR key GLOB 'pending_delete/*'").fetchone()
                and not db.execute("SELECT 1 FROM idempotency_receipts").fetchone()
                and not db.execute("SELECT 1 FROM restore_stages").fetchone(), 422,
                "INVALID_BACKUP", "Portable backups cannot contain active ownership, retry secrets or model credentials.")
        config = db.execute("SELECT * FROM model_connection").fetchone() if "model_connection" in tables else None
        if config:
            target = endpoint(config["base_url"])
            require(config["provider"] == "openai_compatible" and config["api_key"] is None and config["jev_key"] is None
                    and not any(config[name] for name in ("use_jev", "auto_analyze", "allow_insecure"))
                    and config["schema_support"] == "unknown" and target and target[0] == config["base_url"],
                    422, "INVALID_BACKUP", "Portable model settings cannot contain credentials or active consent.")
        for digest, size in db.execute("SELECT DISTINCT b.hash,b.byte_size FROM blobs b "
                                       "JOIN source_revisions r ON r.blob_hash=b.hash"):
            require(entries.get(f"blobs/{digest}", {}).get("byteSize") == size, 422,
                    "MISSING_BLOB", "A referenced source blob is missing.")
        for key, query in (("notebookCount", "SELECT COUNT(*) FROM notebooks"), ("sourceCount", "SELECT COUNT(*) FROM sources")):
            require(db.execute(query).fetchone()[0] == manifest[key], 422, "INVALID_BACKUP",
                    "Backup counts do not match its database.")
        for digest, text in db.execute("SELECT r.content_hash,t.text FROM source_revisions r "
                                       "LEFT JOIN source_texts t ON t.revision_id=r.id"):
            require(isinstance(text, str) and sha256(text) == digest, 422,
                    "INVALID_SOURCE_TEXT", "Normalized source text is missing or corrupt.")
        for text, digest, first, last, original in db.execute("""
            SELECT c.text,c.text_hash,c.source_start,c.source_end,t.text FROM chunks c
            JOIN source_texts t ON t.revision_id=c.source_revision_id
        """):
            require(sha256(text) == digest and original[first:last] == text, 422,
                    "INVALID_CHUNK", "Chunk offsets or text hash do not match the source.")
        for quote, first, last, text in db.execute("SELECT e.quote,e.start_cp,e.end_cp,c.text FROM evidence e "
                                                   "JOIN chunks c ON c.id=e.chunk_id"):
            require(text[first:last] == quote, 422,
                    "EVIDENCE_MISMATCH", "Backup evidence does not match its immutable source anchor.")
        check_study(db, api, tables)
        for scene, scope in db.execute("SELECT scene_json,scope_snapshot_json FROM diagram_versions"):
            require(api.validates({"$ref": "domain.schema.json#/$defs/Scene"}, json.loads(scene))
                    and api.validates({"$ref": "domain.schema.json#/$defs/Scope"}, json.loads(scope)),
                    422, "INVALID_SCENE", "A saved scene does not match the domain contract.")


def stage_archive(path, stage):
    invalid = "Use an unmodified Chronoscribble ZIP backup with stored entries."
    api = Api()
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            by_name = {item.filename: item for item in infos}
            require(not archive.comment and 1 <= len(infos) <= LIMITS["maxEntries"] and len(infos) == len(by_name)
                    and all(item.compress_type == zipfile.ZIP_STORED and item.flag_bits == 0x800
                            and not (item.extra or item.comment or item.external_attr)
                            and item.file_size == item.compress_size for item in infos)
                    and sum(item.file_size for item in infos) <= LIMITS["maxTotalEntryBytes"],
                    422, "INVALID_BACKUP", invalid)
            manifest_info = by_name.get("manifest.json")
            require(manifest_info and manifest_info.file_size <= 1_000_000, 422,
                    "INVALID_BACKUP", "Backup manifest is missing or too large.")
            manifest = json.loads(archive.read(manifest_info))
            require(api.validates(read_contract("backup-manifest.schema.json"), manifest), 422,
                    "UNSUPPORTED_BACKUP", "The backup format is unsupported.")
            names = set()
            for entry in manifest["files"]:
                name, kind = entry["path"], entry["kind"]
                valid_path = ((name == "workspace.sqlite" and kind == "database") or ASSETS.get(name) == kind
                              or (kind == "blob" and bool(re.fullmatch(r"blobs/[a-f0-9]{64}", name))))
                require(valid_path and name not in names, 422, "INVALID_BACKUP_PATH",
                        "Backup contains an unsupported or duplicate path.")
                names.add(name)
                info = by_name.get(name)
                require(info and info.file_size == entry["byteSize"], 422,
                        "INVALID_BACKUP", "Backup entry is missing or truncated.")
                destination = stage / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                checksum = hashlib.sha256()
                with archive.open(info) as data, destination.open("xb") as output:
                    for part in iter(lambda: data.read(65536), b""):
                        checksum.update(part)
                        output.write(part)
                digest = checksum.hexdigest()
                require(digest == entry["sha256"] and (kind != "blob" or name == f"blobs/{digest}"),
                        422, "CHECKSUM_MISMATCH", "Backup entry checksum does not match.")
                if name in ASSETS:
                    require(digest == sha256(asset_path(name).read_bytes()), 422,
                            "UNSUPPORTED_ASSETS", "This backup needs a different font or renderer version.")
            require(names == set(by_name) - {"manifest.json"} and {"workspace.sqlite", *ASSETS} <= names,
                    422, "INVALID_BACKUP", "Required backup entries are missing or the manifest differs from the archive.")
        database = stage / "workspace.sqlite"
        validate_database(database, manifest, api)
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE")
                migrate(db)
                require(not db.execute("PRAGMA foreign_key_check").fetchone(), 422,
                        "INVALID_DATABASE", "The migrated backup failed its foreign key check.")
        return manifest
    except (ValueError, UnicodeError, zipfile.BadZipFile, sqlite3.DatabaseError, EOFError, OverflowError):
        raise AppError(422, "INVALID_BACKUP", invalid) from None


class RestoreRoutes:
    def __init__(self, app):
        self.app = app
        self.store = app.store

    async def upload(self, request, _, __, operation, _hash):
        path = self.app.sources.managed_dir("artifacts") / new_id()
        digest, size = hashlib.sha256(), 0
        complete = False
        try:
            with path.open("xb") as file:
                async with asyncio.timeout(60):
                    async for chunk in request.content.iter_chunked(65536):
                        size += len(chunk)
                        require(size <= LIMITS["maxArchiveBytes"], 413, "BACKUP_TOO_LARGE",
                                "Restore archives are limited to 256 MiB.")
                        digest.update(chunk)
                        file.write(chunk)
            checksum = digest.hexdigest()
            route, key = request.rel_url.raw_path, request.headers.get("Idempotency-Key")
            artifact = {"id": path.name, "mediaType": "application/zip", "byteSize": size,
                        "sha256": checksum, "createdAt": stamp()}
            with self.store.transaction():
                previous = self.app.receipt(request, route, key, checksum) if key else None
                if previous:
                    return self.app.response(previous, revision=False)
                self.store.run("INSERT INTO managed_artifacts VALUES (?,NULL,?,?,?,?,NULL)", path.name,
                               artifact["mediaType"], size, checksum, artifact["createdAt"])
                response = self.app.finish(operation, request, route, key, checksum, Reply(artifact, 201))
            complete = True
            return response
        finally:
            if not complete:
                path.unlink(missing_ok=True)

    async def check(self, artifact_id, stage):
        path = self.app.sources.managed_dir("artifacts") / artifact_id
        row = self.store.one("SELECT * FROM managed_artifacts WHERE id=?", artifact_id)
        require(row and path.resolve() == path and path.is_file(), 404, "NOT_FOUND", "Artifact is unavailable.")
        require(row["media_type"] == "application/zip"
                and path.stat().st_size == row["byte_size"] <= LIMITS["maxArchiveBytes"], 422,
                "INVALID_BACKUP", "Choose an Chronoscribble full backup.")
        def verify():
            with path.open("rb") as file:
                require(hashlib.file_digest(file, "sha256").hexdigest() == row["sha256"], 422,
                        "CHECKSUM_MISMATCH", "Backup upload checksum is invalid.")
            return stage_archive(path, stage)

        return await finish_file_work(verify)

    async def validate(self, request, _, body, operation, request_hash):
        require(self.app.active_writes == 1, 409, "WORKSPACE_BUSY",
                "Wait for active operations to finish before backup or restore.")
        route, key = request.rel_url.raw_path, request.headers.get("Idempotency-Key")
        previous = self.app.receipt(request, route, key, request_hash) if key else None
        if previous:
            return self.app.response(previous, revision=False)
        artifact = body["uploadArtifactId"]
        stage_id = new_id()
        with tempfile.TemporaryDirectory(dir=self.store.root.parent, prefix=f".chronoscribble-restore-{stage_id}-") as staging:
            manifest = await self.check(artifact, Path(staging))
        manifest_hash, token = sha256(compact(manifest)), secrets.token_urlsafe(32)
        with self.store.transaction():
            job = self.app.sources.new_job("restore_validate", None, {"uploadArtifactId": artifact})
            self.store.run("INSERT INTO restore_stages VALUES (?,?,?,?,?)", job, stage_id,
                           manifest_hash, sha256(token), int(time.time() * 1000) + 900_000)
            self.app.sources.finish_job(job, {
                "kind": "restore_validation", "confirmationToken": token, "manifestHash": manifest_hash,
                "notebookCount": manifest["notebookCount"], "sourceCount": manifest["sourceCount"],
                "warnings": ["Applying replaces the open workspace. The previous workspace is retained in a sibling rollback folder. Model weights and temporary exports are excluded."],
            })
            return self.app.finish(operation, request, route, key, request_hash, Reply(self.app.sources.job(job), 202))

    async def apply(self, request, _, body, operation, request_hash):
        require(self.app.active_writes == 1 and not self.app.extraction.active_job, 409, "WORKSPACE_BUSY",
                "Wait for active operations to finish before backup or restore.")
        route, key = request.rel_url.raw_path, request.headers.get("Idempotency-Key")
        previous = self.app.receipt(request, route, key, request_hash) if key else None
        if previous:
            return self.app.response(previous, revision=False)
        stage = self.store.one("SELECT * FROM restore_stages WHERE validation_job_id=?", body["validationJobId"])
        require(stage and stage["expires_at"] > int(time.time() * 1000)
                and stage["manifest_hash"] == body["manifestHash"]
                and hmac.compare_digest(stage["token_hash"], sha256(body["confirmationToken"])), 409,
                "RESTORE_CONFIRMATION_INVALID", "Validate the backup again and confirm its summary.")
        job = self.store.one("SELECT input_json FROM jobs WHERE id=?", body["validationJobId"])
        artifact = json.loads(job["input_json"])["uploadArtifactId"]
        root = self.store.root
        self.app.maintenance = True
        try:
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".chronoscribble-restore-") as directory:
                staged = Path(directory)
                manifest = await self.check(artifact, staged)
                require(sha256(compact(manifest)) == stage["manifest_hash"], 409,
                        "RESTORE_CONFIRMATION_INVALID", "Validate the backup again and confirm its summary.")
                self.switch(staged)
        finally:
            self.app.maintenance = False
        self.app.renew_launcher()
        with self.store.transaction():
            job_id = self.app.sources.new_job("restore_apply", None, {})
            self.app.sources.finish_job(job_id, {
                "kind": "restore_applied", "notebookCount": manifest["notebookCount"],
                "workspaceGeneration": int(time.time() * 1000), "requiresReload": True,
            })
            return self.app.finish(operation, request, route, key, request_hash,
                                   Reply(self.app.sources.job(job_id), 202))

    def switch(self, staged):
        root = self.store.root
        require(staged.parent == root.parent and staged.resolve() == staged and root.resolve() == root,
                422, "INVALID_WORKSPACE", "Invalid restore staging path.")
        rollback = root.with_name(f"{root.name}.rollback-{new_id()}")
        journal = self.store.restore_journal
        with journal.open("x", encoding="utf-8") as file:
            file.write(compact({"rollback": str(rollback), "pid": os.getpid()}))
            file.flush()
            os.fsync(file.fileno())
        moved = False
        try:
            self.store.close()
            root.rename(rollback)
            moved = True
            staged.rename(root)
            self.store.reopen()
            require(not self.store.one("PRAGMA foreign_key_check"), 422, "INVALID_DATABASE",
                    "Restored workspace failed its final check.")
            journal.unlink()
        except BaseException:
            self.store.close()
            if moved:
                if root.exists():
                    root.rename(root.with_name(f"{root.name}.failed-{new_id()}"))
                rollback.rename(root)
            self.store.reopen()
            journal.unlink()
            raise
