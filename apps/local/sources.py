import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiohttp import web

from .contracts import AppError, DEFAULTS, ROOT, Reply, compact, new_id, require, stamp
from .parse_pdf import normalize_text

INGESTION = DEFAULTS["ingestion"]
PDF_PARSER = "pypdf-markdown-locations-v2"
TEXT_PARSER = "text-nfc-lf-v2"


def normalize(text):
    return normalize_text(text)


FLATTENED_HEADING = re.compile(r"(?<!\w)(\d{1,2}\.\s+[A-ZÀ-Ỹ][\w+/# .–-]{2,65}\([^()\n]{2,95}\))(?=\s*\w)")
FLATTENED_ITEM = re.compile(r"(?<=[.?!:;])\s*([A-Z][\w +/#-]{2,48} \([^()\n]{2,100}\)):\s*")


def restore_flattened_headings(text):
    if "\n" in text or len(list(FLATTENED_HEADING.finditer(text))) < 2:
        return text
    text = FLATTENED_HEADING.sub(r"\n\n## \1\n\n", text)
    text = re.sub(r"(So sánh nhanh(?: hai thành phần)?|Luồng hoạt động(?: thực tế)?)(?=[A-ZÀ-Ỹ])",
                  r"\n\n## \1\n\n", text)
    text = FLATTENED_ITEM.sub(r"\n\n- **\1:** ", text)
    text = re.sub(r"(?<=[.?!:;])\s*(Ưu điểm|Nhược điểm|Advantages|Limitations):\s*", r"\n  - **\1:** ", text)
    return re.sub(r"\$\$([^$]*?)\$\$", r"\n\n$$\1$$\n\n", text)


def normalize_source(text):
    fence = None
    lines = []
    for line in restore_flattened_headings(normalize(text)).split("\n"):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker and (fence is None or marker[1].startswith(fence)):
            fence = marker[1] if fence is None else None
            lines.append(line)
        elif fence or line.startswith(("    ", "\t")):
            lines.append(line)
        else:
            suffix = "  " if line.endswith("  ") and line.strip() else ""
            indent = re.match(r"^[ \t]*", line)[0]
            lines.append(indent + re.sub(r"[^\S\n]+", " ", line[len(indent):].rstrip()) + suffix)
    return "\n".join(lines)


def sha256(data):
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


async def finish_file_work(action, *args):
    # Keep the workspace operation active until its file writes have stopped.
    task = asyncio.create_task(asyncio.to_thread(action, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


def chunks(text, *, structured=False):
    limit = INGESTION["chunkTargetCodePoints"]
    boundaries = []
    for match in re.finditer(r"\n[ \t]*\n+", text):
        line = text[text.rfind("\n", 0, match.start()) + 1:match.start()]
        if not structured or not re.match(r"^ {0,3}#{1,6} +\S", line):
            boundaries.append(match.end())
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            lower = start + limit // 2
            index = bisect_right(boundaries, end)
            newline = text.rfind("\n", lower, end)
            if index and boundaries[index - 1] >= lower:
                end = boundaries[index - 1]
            elif newline >= 0:
                end = newline + 1
            elif structured:
                line_start = text.rfind("\n", start, end) + 1
                if line_start > start and text[line_start:end].lstrip().startswith("|"):
                    end = line_start
        yield start, end, text[start:end]
        if end == len(text):
            break
        start = end if structured else end - 120


def file_kind(name, media_type):
    extension = name.lower().rsplit(".", 1)[-1]
    if extension == "pdf" and media_type == "application/pdf":
        return "pdf"
    if extension in ("md", "markdown") and media_type in ("text/markdown", "text/plain", "application/octet-stream"):
        return "markdown"
    if extension == "txt" and media_type in ("text/plain", "application/octet-stream"):
        return "text"
    raise AppError(415, "UNSUPPORTED_MEDIA_TYPE", "Choose a text PDF, UTF-8 Markdown or TXT file.")


async def parse_file(path, data, kind, *, input_path=None):
    pdf = data.startswith(b"%PDF-")
    if kind != "pdf":
        require(b"\0" not in data and not pdf, 415, "UNSUPPORTED_MEDIA_TYPE", "The file is not UTF-8 text.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AppError(422, "INVALID_DOCUMENT", "The file must use UTF-8 encoding.") from None
        require(normalize(text).strip(), 422, "INVALID_DOCUMENT", "The document is empty.")
        require(len(text) <= INGESTION["maxInlineTextCodePoints"], 413, "PAYLOAD_TOO_LARGE",
                "The extracted text is too large.")
        return text, TEXT_PARSER, []

    require(pdf, 415, "UNSUPPORTED_MEDIA_TYPE", "The file does not have a PDF signature.")
    invalid_document = "The PDF could not be parsed within the resource limits."
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        output = Path(directory) / "text.json"
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "apps.local.parse_pdf", str(input_path or path), str(output),
                cwd=ROOT,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            raise AppError(503, "PARSER_UNAVAILABLE", "The PDF parser could not start.") from None
        try:
            await asyncio.wait_for(process.wait(), timeout=30)
        except (TimeoutError, asyncio.CancelledError) as error:
            if process.returncode is None:
                process.kill()
                await process.wait()
            if isinstance(error, asyncio.CancelledError):
                raise
            raise AppError(422, "INVALID_DOCUMENT", invalid_document) from None
        require(process.returncode != 2, 422, "ENCRYPTED_DOCUMENT", "The PDF is password protected.")
        require(process.returncode == 0 and output.is_file(), 422, "INVALID_DOCUMENT", invalid_document)
        parsed = json.loads(output.read_text(encoding="utf-8"))
    require(parsed["text"].strip(), 422, "SOURCE_NEEDS_OCR", "This PDF needs a text layer before it can be analyzed.")
    return parsed["text"], PDF_PARSER, parsed["locations"]


class Sources:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        self.handlers = {
            "listSources": self.list_sources,
            "getSource": lambda _, p, __: self.source(p["notebookId"], p["sourceId"]),
            "createTextSource": self.create_text,
            "listSourceRevisions": self.list_revisions,
            "listChunks": self.list_chunks,
            "createUpload": self.create_upload,
            "getSourceAnalysis": self.source_analysis,
            "listJobs": self.list_jobs,
            "getJob": lambda _, p, __: self.job(p["jobId"]),
            "listJobEvents": self.job_events,
            "getJobResult": self.job_result,
            "cancelJob": self.cancel_job,
        }
        self.streaming_handlers = {
            "putUploadContent": self.put_bytes,
            "finalizeUpload": self.finalize,
            "cancelUpload": self.cancel,
            "downloadSourceRevision": self.download,
        }

    def source(self, notebook_id, source_id):
        row = self.store.one(
            "SELECT * FROM sources WHERE notebook_id=? AND id=? AND status<>'deleted'", notebook_id, source_id,
        )
        require(row, 404, "NOT_FOUND", "Source not found.")
        return self.source_view(row)

    def source_view(self, row):
        result = {
            "id": row["id"], "notebookId": row["notebook_id"],
            "title": row["title"], "kind": row["kind"], "addedBy": row["added_by"],
            "status": row["status"], "sourceLang": row["source_lang"], "revision": row["revision"],
            "addedAt": row["added_at"],
        }
        for key, column in (("activeRevisionId", "active_revision_id"), ("url", "url")):
            if row[column]:
                result[key] = row[column]
        return result

    def list_sources(self, request, p, _):
        notebook_id = p["notebookId"]
        rows = self.store.all(
            """WITH analyses AS (
                SELECT id,state,progress_json,result_json,
                       json_extract(input_json,'$.explicit') AS explicit,
                       json_extract(input_json,'$.runId') AS study_run,
                       json_extract(input_json,'$.sourceId') AS source_id,
                       json_extract(input_json,'$.revisionId') AS revision_id,
                       row_number() OVER (PARTITION BY json_extract(input_json,'$.sourceId'),
                                                       json_extract(input_json,'$.revisionId')
                                          ORDER BY rowid DESC) AS latest
                FROM jobs WHERE notebook_id=? AND kind='extract' AND json_extract(input_json,'$.provider')='connected'
            )
            SELECT s.*,a.state AS analysis_state,a.progress_json AS analysis_progress,
                   (a.state='succeeded' AND a.explicit=1 AND a.study_run IS NULL AND json_extract(a.result_json,'$.changeId') IS NULL
                   AND NOT EXISTS (SELECT 1 FROM change_sets c
                                   WHERE c.notebook_id=s.notebook_id AND c.operation_id='extraction:'||a.id))
                   AS review_pending
            FROM sources s LEFT JOIN analyses a ON a.source_id=s.id AND a.revision_id=s.active_revision_id AND a.latest=1
            WHERE s.notebook_id=? AND s.status<>'deleted' ORDER BY s.added_at DESC,s.id""",
            notebook_id, notebook_id,
        )
        sources = []
        for row in rows:
            source = self.source_view(row)
            if row["analysis_state"]:
                source["analysis"] = {"state": row["analysis_state"], "progress": json.loads(row["analysis_progress"]),
                                      "reviewPending": bool(row["review_pending"])}
            sources.append(source)
        return self.app.page(sources, request)

    def revisions(self, p):
        self.source(p["notebookId"], p["sourceId"])
        revisions = []
        for row in self.store.all(
            "SELECT * FROM source_revisions WHERE notebook_id=? AND source_id=? ORDER BY ordinal DESC,id",
            p["notebookId"], p["sourceId"],
        ):
            view = {
                "id": row["id"], "sourceId": row["source_id"], "ordinal": row["ordinal"],
                "contentHash": row["content_hash"], "parserVersion": row["parser_version"],
                "mediaType": row["media_type"], "byteSize": row["byte_size"], "createdAt": row["created_at"],
            }
            if row["blob_hash"]:
                view["blobHash"] = row["blob_hash"]
            revisions.append(view)
        return revisions

    def list_revisions(self, request, p, _):
        return self.app.page(self.revisions(p), request)

    def revision(self, p):
        row = next((row for row in self.revisions(p) if row["id"] == p["sourceRevisionId"]), None)
        require(row, 404, "NOT_FOUND", "Revision not found.")
        return row

    def list_chunks(self, request, p, _):
        revision = self.revision(p)
        rows = self.store.all(
            "SELECT * FROM chunks WHERE notebook_id=? AND source_revision_id=? ORDER BY chunk_index,id",
            p["notebookId"], revision["id"],
        )
        page = self.app.page([{
            "id": row["id"], "sourceRevisionId": row["source_revision_id"], "index": row["chunk_index"],
            "text": row["text"], "textHash": row["text_hash"], "sourceStart": row["source_start"],
            "sourceEnd": row["source_end"], "locator": json.loads(row["locator_json"]),
        } for row in rows], request)
        if page["items"] and request.query.get("include") == "reviewedConcepts":
            chunks_by_id = {chunk["id"]: chunk for chunk in page["items"]}
            placeholders = ",".join("?" for _ in chunks_by_id)
            reviewed = defaultdict(list)
            for row in self.store.all(f"""
                SELECT DISTINCT e.chunk_id, cc.concept_id, e.start_cp, e.end_cp
                FROM evidence e
                JOIN concept_content_evidence ce ON ce.notebook_id=e.notebook_id AND ce.evidence_id=e.id
                JOIN concept_contents cc ON cc.notebook_id=ce.notebook_id AND cc.id=ce.content_id
                JOIN concepts c ON c.notebook_id=cc.notebook_id AND c.id=cc.concept_id
                WHERE e.notebook_id=? AND e.chunk_id IN ({placeholders})
                AND e.review_status<>'rejected' AND cc.review_status<>'rejected' AND c.status='active'
                AND ((e.review_status='accepted' AND cc.review_status='accepted')
                     OR (e.match_status='exact' AND EXISTS (SELECT 1 FROM study_content x WHERE x.content_id=cc.id)))
                ORDER BY e.start_cp,e.end_cp,cc.concept_id
            """, p["notebookId"], *chunks_by_id):
                reviewed[row["chunk_id"]].append({
                    "conceptId": row["concept_id"], "start": row["start_cp"], "end": row["end_cp"],
                })
            for chunk in page["items"]:
                chunk["reviewedConcepts"] = reviewed[chunk["id"]]
        return page

    def managed_dir(self, name):
        path = self.store.root / name
        require(path.resolve() == path, 422, "INVALID_WORKSPACE", "Invalid managed data directory.")
        path.mkdir(exist_ok=True)
        return path

    def save_blob(self, data, digest):
        directory = self.managed_dir("blobs")
        target = directory / digest
        require(target.resolve() == target, 422, "INVALID_WORKSPACE", "Invalid managed data file.")
        if target.is_file():
            with target.open("rb") as file:
                require(hashlib.file_digest(file, "sha256").hexdigest() == digest, 422, "BLOB_CORRUPT",
                        "A file with this checksum is damaged. Restore a verified backup before importing it.")
            return
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
            pending = directory / os.path.basename(temp.name)
            try:
                temp.write(data)
                temp.flush()
                os.fsync(temp.fileno())
                temp.close()
                pending.replace(target)
            finally:
                temp.close()
                pending.unlink(missing_ok=True)

    async def download(self, request, p, *_):
        revision = self.revision(p)
        digest = revision.get("blobHash")
        require(digest and re.fullmatch(r"[a-f0-9]{64}", digest), 410,
                "SOURCE_CONTENT_UNAVAILABLE", "The original file is unavailable.")
        path = self.managed_dir("blobs") / digest
        require(path.resolve() == path and path.is_file(), 410,
                "SOURCE_CONTENT_UNAVAILABLE", "The original file is unavailable.")
        media_type = revision["mediaType"]
        suffix = "pdf" if media_type == "application/pdf" else "txt"
        return web.FileResponse(path, headers={
            "Content-Type": media_type,
            "Content-Disposition": f'attachment; filename="source.{suffix}"',
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
        })

    def create_text(self, _, p, body):
        require(not body.get("url") or re.match(r"^https?://", body["url"], re.I), 422,
                "INVALID_REQUEST", "Source links must use HTTP or HTTPS.")
        data = body["text"].encode("utf-8")
        media_type = "text/markdown" if body["kind"] == "markdown" else "text/plain"
        text = normalize_source(body["text"])
        require(text.strip(), 422, "INVALID_DOCUMENT", "The document has no readable text.")
        notebook = p["notebookId"]
        self.check_import_references(notebook, body)
        digest = sha256(data)
        self.save_blob(data, digest)
        return Reply(self.import_source(notebook, {**body, "text": text}, digest, len(data), media_type, TEXT_PARSER), 202)

    def check_import_references(self, notebook_id, body):
        for topic_id in body["topicIds"]:
            self.check_reference("topics", notebook_id, topic_id)
        if body.get("targetConceptId"):
            self.check_reference("concepts", notebook_id, body["targetConceptId"])

    def import_source(self, notebook_id, body, digest, size, media_type, parser, *, schedule=True):
        topic_ids = body["topicIds"]
        target_id = body.get("targetConceptId")
        text = body["text"]
        duplicate = self.store.one(
            "SELECT s.id,r.ordinal,r.parser_version FROM sources s JOIN source_revisions r ON s.active_revision_id=r.id "
            "WHERE s.notebook_id=? AND s.status<>'deleted' AND r.blob_hash=?", notebook_id, digest,
        )
        source_id = duplicate["id"] if duplicate else new_id()
        new_revision = not duplicate or duplicate["parser_version"] != parser
        if duplicate and not new_revision:
            new_revision = not self.store.one("""
                SELECT 1 FROM sources s JOIN source_texts t ON t.revision_id=s.active_revision_id
                JOIN chunks k ON k.source_revision_id=s.active_revision_id WHERE s.id=?
            """, source_id)
        if new_revision:
            time, revision = stamp(), new_id()
            ordinal = duplicate["ordinal"] + 1 if duplicate else 1
            self.store.run("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", digest, size, time)
            if not duplicate:
                self.store.run(
                    "INSERT INTO sources VALUES (?,?,?,?,'user','ready','unknown',?,?,1,?)",
                    source_id, notebook_id, body["title"].strip(), body["kind"], body.get("url"), revision, time,
                )
            self.store.run(
                "INSERT INTO source_revisions VALUES (?,?,?,?,?,?,?,?,?,?)",
                revision, notebook_id, source_id, ordinal, sha256(text), digest, parser, media_type, size, time,
            )
            self.store.run("INSERT INTO source_texts VALUES (?,?)", revision, text)
            locations = body.get("locations", [])
            ends = [item["end"] for item in locations]
            spans = chunks(text, structured=body["kind"] in ("pdf", "markdown") or bool(re.search(r"(?m)^#{1,6} \S", text)))
            for index, (start, end, value) in enumerate(spans):
                ranges = []
                for i in range(bisect_right(ends, start), len(locations)):
                    item = locations[i]
                    if item["start"] >= end:
                        break
                    ranges.append(item)
                self.store.run("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?)",
                               new_id(), notebook_id, revision, index, value, sha256(value), start, end,
                               compact({"pdf": ranges} if ranges else {}))
            if duplicate:
                self.store.run("UPDATE sources SET active_revision_id=?,revision=revision+1 WHERE id=?",
                               revision, source_id)
        for topic_id in topic_ids:
            self.store.run("INSERT OR IGNORE INTO topic_sources VALUES (?,?,?)", notebook_id, topic_id, source_id)
        if target_id:
            self.store.run("INSERT OR IGNORE INTO concept_suggested_sources VALUES (?,?,?)", notebook_id, target_id, source_id)
        self.store.touch(notebook_id, new_revision or bool(topic_ids or target_id))
        source = self.source(notebook_id, source_id)
        job_id = self.new_job("ingest", notebook_id, {
            "notebookId": notebook_id, "sourceId": source_id, "blobHash": digest,
        })
        self.finish_job(job_id, {"kind": "ingest", "source": source})
        if new_revision and schedule:
            self.app.extraction.queue_import(notebook_id, source)
        return {"source": source, "job": self.job(job_id)}

    def check_reference(self, table, notebook_id, identifier):
        query = {
            "topics": "SELECT 1 FROM topics WHERE notebook_id=? AND id=? AND status='active'",
            "concepts": "SELECT 1 FROM concepts WHERE notebook_id=? AND id=? AND status='active'",
        }[table]
        require(self.store.one(query, notebook_id, identifier), 404, "NOT_FOUND",
                "Topic not found." if table == "topics" else "Concept not found.")

    def upload(self, p):
        row = self.store.one(
            "SELECT * FROM uploads WHERE notebook_id=? AND id=? AND status<>'canceled' AND expires_at>?",
            p["notebookId"], p["uploadId"], stamp(),
        )
        require(row, 404, "NOT_FOUND", "Upload not found or expired.")
        return row

    @staticmethod
    def upload_view(row):
        return {
            "id": row["id"], "notebookId": row["notebook_id"], "fileName": row["file_name"],
            "mediaType": row["media_type"], "byteSize": row["byte_size"],
            "status": row["status"], "expiresAt": row["expires_at"],
        }

    def create_upload(self, _, p, body):
        file_kind(body["fileName"], body["mediaType"])
        require(body["byteSize"] > 0, 422, "INVALID_DOCUMENT", "The document is empty.")
        require(body["byteSize"] <= INGESTION["maxUploadBytes"], 413, "PAYLOAD_TOO_LARGE",
                "The file exceeds the 50 MiB limit.")
        require(not body.get("targetSourceId"), 422, "UNSUPPORTED_IN_PHASE",
                "Replacing source revisions is not available in this milestone.")
        for key, table in (("topicId", "topics"), ("targetConceptId", "concepts")):
            if body.get(key):
                self.check_reference(table, p["notebookId"], body[key])
        upload_id = new_id()
        expires = stamp(datetime.now(timezone.utc) + timedelta(minutes=INGESTION["uploadSessionTtlMinutes"]))
        self.store.run(
            "INSERT INTO uploads VALUES (?,?,?,?,?,?,'pending',?,NULL,?,?)",
            upload_id, p["notebookId"], body["fileName"], body["mediaType"], body["byteSize"],
            body.get("sha256"), body.get("topicId"), body.get("targetConceptId"), expires,
        )
        return Reply(self.upload_view(self.upload({**p, "uploadId": upload_id})), 201)

    async def put_bytes(self, request, p, _, operation, request_hash):
        upload = self.upload(p)
        require(upload["status"] == "pending", 409, "INVALID_UPLOAD_STATE", "This upload already has bytes.")
        require(request.content_length is None or request.content_length == upload["byte_size"], 422,
                "INVALID_REQUEST", "The byte count does not match the upload.")
        target = self.managed_dir("staging") / upload["id"]
        pending = target.with_suffix(".part")
        require(target.resolve() == target and pending.resolve() == pending, 422,
                "INVALID_WORKSPACE", "Invalid managed data file.")
        size = 0
        try:
            with pending.open("xb") as file:
                async with asyncio.timeout(60):
                    async for chunk in request.content.iter_chunked(65536):
                        size += len(chunk)
                        require(size <= upload["byte_size"], 413, "PAYLOAD_TOO_LARGE", "Too many upload bytes.")
                        file.write(chunk)
            require(size == upload["byte_size"], 422, "INVALID_REQUEST", "The upload is incomplete.")
            pending.replace(target)
            with self.store.transaction():
                self.store.run("UPDATE uploads SET status='uploaded' WHERE id=?", upload["id"])
                return self.app.finish(operation, request, request.rel_url.raw_path, None, request_hash,
                                       self.upload_view(self.upload(p)))
        finally:
            pending.unlink(missing_ok=True)

    async def finalize(self, request, p, body, operation, request_hash):
        path, key = request.rel_url.raw_path, request.headers.get("Idempotency-Key")
        previous = self.app.receipt(request, path, key, request_hash) if key else None
        if previous:
            return self.app.response(previous, revision=False)
        upload = self.upload(p)
        receipt = self.store.one("SELECT response_json FROM upload_receipts WHERE upload_id=?", upload["id"])
        if receipt:
            with self.store.transaction():
                return self.app.finish(operation, request, path, key, request_hash,
                                       Reply(json.loads(receipt["response_json"]), 202))
        require(upload["status"] == "uploaded", 409, "INVALID_UPLOAD_STATE", "Upload the bytes before finalizing.")
        staged = self.managed_dir("staging") / upload["id"]
        require(staged.resolve() == staged and staged.is_file(), 422, "INVALID_WORKSPACE", "Invalid managed data file.")
        require(staged.stat().st_size == upload["byte_size"], 422, "INVALID_REQUEST", "The upload is incomplete.")
        data = await asyncio.to_thread(staged.read_bytes)
        digest = await asyncio.to_thread(sha256, data)
        require(all(not expected or expected == digest for expected in (body.get("sha256"), upload["expected_sha256"])),
                422, "HASH_MISMATCH", "The file checksum does not match.")
        kind = file_kind(upload["file_name"], upload["media_type"])
        text, parser, locations = await parse_file(staged, data, kind)
        text = normalize(text) if kind == "pdf" else normalize_source(text)
        require(text.strip(), 422, "INVALID_DOCUMENT", "The document has no readable text.")
        input_data = {
            "title": upload["file_name"], "kind": kind, "text": text, "locations": locations,
            "topicIds": [upload["topic_id"]] if upload["topic_id"] else [],
            "targetConceptId": upload["target_concept_id"],
        }
        self.check_import_references(p["notebookId"], input_data)
        await finish_file_work(self.save_blob, data, digest)
        with self.store.transaction():
            self.check_import_references(p["notebookId"], input_data)
            result = self.import_source(p["notebookId"], input_data, digest, len(data), upload["media_type"], parser)
            self.store.run("UPDATE uploads SET status='finalized' WHERE id=?", upload["id"])
            self.store.run("INSERT INTO upload_receipts VALUES (?,?)", upload["id"], compact(result))
            response = self.app.finish(operation, request, path, key, request_hash, Reply(result, 202))
        staged.unlink(missing_ok=True)
        return response

    async def cancel(self, request, p, _, operation, request_hash):
        upload = self.upload(p)
        require(upload["status"] != "finalized", 409, "INVALID_UPLOAD_STATE", "The source has already been imported.")
        target = self.managed_dir("staging") / upload["id"]
        target.unlink(missing_ok=True)
        target.with_suffix(".part").unlink(missing_ok=True)
        with self.store.transaction():
            self.store.run("UPDATE uploads SET status='canceled' WHERE id=?", upload["id"])
            return self.app.finish(operation, request, request.rel_url.raw_path, None, request_hash, Reply(status=204))

    def new_job(self, kind, notebook_id, data):
        job_id, time, payload = new_id(), stamp(), compact(data)
        self.store.run(
            "INSERT INTO jobs (id,notebook_id,kind,state,attempt_count,input_hash,input_json,progress_json,created_at,updated_at) "
            "VALUES (?,?,?,'queued',0,?,?,?,?,?)",
            job_id, notebook_id, kind, sha256(payload), payload, '{"stage":"queued","completed":0}', time, time,
        )
        self.event(job_id, "job.queued", "queued")
        return job_id

    def event(self, job_id, event, stage):
        seq = self.store.one("SELECT COALESCE(MAX(seq),0)+1 seq FROM job_events WHERE job_id=?", job_id)["seq"]
        self.store.run("INSERT INTO job_events VALUES (?,?,?,?,?,?)",
                       new_id(), job_id, seq, event, stamp(), compact({"stage": stage}))

    def finish_job(self, job_id, result, *, total=1):
        self.store.run(
            "UPDATE jobs SET state='succeeded',attempt_count=MAX(attempt_count,1),progress_json=?,result_json=?,"
            "lease_owner=NULL,lease_until=NULL,updated_at=? WHERE id=?",
            compact({"stage": "complete", "completed": total, "total": total}), compact(result), stamp(), job_id,
        )
        self.event(job_id, "job.completed", "complete")

    def fail_job(self, job_id, error):
        details = {"code": error.code, "message": str(error), "requestId": new_id(), "retryable": error.status >= 500}
        self.store.run("UPDATE jobs SET state='failed',error_json=?,lease_owner=NULL,lease_until=NULL,updated_at=? WHERE id=?",
                       compact(details), stamp(), job_id)
        self.event(job_id, "job.failed", "failed")

    def job(self, job_id):
        row = self.store.one("SELECT * FROM jobs WHERE id=?", job_id)
        require(row, 404, "NOT_FOUND", "Job not found.")
        view = {
            "id": row["id"], "kind": row["kind"], "state": row["state"], "attemptCount": row["attempt_count"],
            "inputHash": row["input_hash"], "progress": json.loads(row["progress_json"]),
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
        }
        if row["notebook_id"]:
            view["notebookId"] = row["notebook_id"]
        if row["error_json"]:
            view["error"] = json.loads(row["error_json"])
        return view

    def list_jobs(self, request, *_):
        rows = self.store.all("SELECT id FROM jobs ORDER BY created_at DESC,id")
        return self.app.page([self.job(row["id"]) for row in rows], request)

    def job_events(self, request, p, _):
        self.job(p["jobId"])
        rows = self.store.all("SELECT * FROM job_events WHERE job_id=? ORDER BY seq", p["jobId"])
        return self.app.page([{
            "id": row["id"], "jobId": row["job_id"], "seq": row["seq"],
            "type": row["type"], "at": row["at"], **json.loads(row["payload_json"]),
        } for row in rows], request)

    def job_result(self, _, p, __):
        require(self.job(p["jobId"])["state"] == "succeeded", 409,
                "JOB_NOT_COMPLETED", "The job has not succeeded.")
        result = json.loads(self.store.one("SELECT result_json FROM jobs WHERE id=?", p["jobId"])["result_json"])
        if result["kind"] == "extraction":
            for field in ("changeId", "conceptId"):
                result.pop(field, None)
        return result

    def cancel_job(self, _, p, __):
        job = self.job(p["jobId"])
        if job["state"] in ("queued", "running", "cancel_requested"):
            self.store.run("UPDATE jobs SET state='canceled',result_json=NULL,lease_owner=NULL,lease_until=NULL,updated_at=? WHERE id=?",
                           stamp(), job["id"])
            self.event(job["id"], "job.canceled", "canceled")
            self.app.extraction.interrupt(job["id"])
        return self.job(job["id"])

    def analysis_job(self, notebook_id, source, *, explicit=False):
        return self.store.one(
            "SELECT id,input_json,result_json,json_extract(input_json,'$.explicit') AS explicit FROM jobs WHERE notebook_id=? AND kind='extract' "
            "AND json_extract(input_json,'$.provider')='connected' "
            "AND (?=0 OR json_extract(input_json,'$.explicit')=1) "
            "AND json_extract(input_json,'$.sourceId')=? AND json_extract(input_json,'$.revisionId')=? "
            "ORDER BY rowid DESC LIMIT 1",
            notebook_id, int(explicit), source["id"], source.get("activeRevisionId", ""),
        )

    def source_analysis(self, _, p, __):
        source = self.source(p["notebookId"], p["sourceId"])
        row = self.analysis_job(p["notebookId"], source)
        job = self.job(row["id"]) if row else None
        profile = self.app.models.config()
        blocker = self.app.extraction.connection_blocker(profile)
        prior = json.loads(row["input_json"]) if row else {}
        structure = "structureOptions" in prior and not prior.get("semanticEngine")
        result = {"job": job, "canAnalyze": blocker is None,
                  "estimate": self.app.extraction.estimate(source, profile if not blocker else None, structure=structure)}
        if not blocker and profile["use_jev"]:
            result["canRecoverStructure"] = True
        if blocker:
            result["blockedReason"] = blocker
        if row and json.loads(row["input_json"]).get("runId"):
            data = json.loads(row["input_json"])
            missing = []
            for chunk in self.store.all("""
                SELECT k.id,k.chunk_index,s.state,s.result_json FROM chunks k
                JOIN study_chunks s ON s.chunk_id=k.id WHERE k.source_revision_id=?
                AND s.run_id=? AND s.state<>'complete' ORDER BY k.chunk_index
            """, source["activeRevisionId"], data["runId"]):
                info = json.loads(chunk["result_json"])
                if info.get("sourceDrafts"):
                    result["sourceDrafts"] = True
                    if info["sourceDrafts"] is True:
                        result["sourceDraftsOutdated"] = True
                code = info.get("code") or (job.get("error") or {}).get("code")
                missing.append({"chunkId": chunk["id"], "index": chunk["chunk_index"],
                                "code": code or "NOT_PROCESSED", "sections": info.get("missing", []),
                                **({"unclassified": info["unclassified"]} if info.get("unclassified") else {})})
            result.update(missing=missing, replacing=bool(missing) and bool(data.get("replace")))
            if data.get("semanticEngine"):
                result["semanticEngine"] = data["semanticEngine"]
                result["semanticRevisionId"] = source["activeRevisionId"]
                if missing and row["result_json"]:
                    result["publishedNotes"] = self.store.one("""
                        SELECT COUNT(DISTINCT c.id) FROM semantic_sources s, json_each(s.nodes_json) n
                        JOIN concepts c ON c.id=json_extract(n.value,'$.id') AND c.status='active'
                        WHERE s.source_id=? AND s.revision_id=? AND c.notebook_id=?
                    """, source["id"], source["activeRevisionId"], p["notebookId"])[0]
                    # Earlier checkpoints only kept the exact quote. Recover its
                    # caption from the same immutable revision, without a model call.
                    legacy = [(item["chunkId"], unit) for item in missing
                              for unit in item.get("unclassified", []) if "context" not in unit]
                    if legacy:
                        from .semantic_units import source_units
                        text = self.store.one("SELECT text FROM source_texts WHERE revision_id=?",
                                              source["activeRevisionId"])
                        if text:
                            chunks = self.store.all("SELECT id,source_start,text FROM chunks WHERE source_revision_id=? "
                                                    "ORDER BY chunk_index", source["activeRevisionId"])
                            starts = {chunk["id"]: chunk["source_start"] for chunk in chunks}
                            captions = {u["start"]: u["context"] for u in source_units(text[0], chunks)}
                            for chunk_id, unit in legacy:
                                unit["context"] = captions.get(starts[chunk_id] + unit["start"], "")
            if row["result_json"]:
                output = json.loads(row["result_json"])
                result.update({field: output[field] for field in (
                    "classifier", "classifierFallback", "ambiguousRelations", "semanticCandidates", "interruptedStage",
                    "usage", "timings")
                               if field in output})
            else:
                output = {}
            if "structureOptions" in data:
                draft = self.structure_outline(source["activeRevisionId"], data["runId"], output)
                if draft is not None:
                    result["draftOutline"] = draft
            return result
        if job and job["state"] == "succeeded":
            result["reviewable"] = bool(row["explicit"])
            output = json.loads(row["result_json"])
            result.update({field: output[field] for field in ("classifier", "classifierFallback") if field in output})
            committed = self.store.one("SELECT id,audit_json FROM change_sets WHERE notebook_id=? AND operation_id=?",
                                       p["notebookId"], f"extraction:{job['id']}")
            if committed:
                result.update(changeId=committed["id"], conceptId=json.loads(committed["audit_json"])["result"]["affectedIds"][0])
                return result
            undo = self.store.one("SELECT 1 FROM change_sets WHERE notebook_id=? AND operation_id=?",
                                  p["notebookId"], f"undo:{output.get('changeId')}")
            if not undo:
                if "changeId" in output:
                    result["changeId"] = output["changeId"]
                result["conceptId"] = output.get("conceptId")
        return result

    def structure_outline(self, revision, run_id, output):
        row = self.store.one("""
            SELECT s.result_json
            FROM study_chunks s JOIN chunks k ON k.id=s.chunk_id
            WHERE k.source_revision_id=? AND s.run_id=? AND k.chunk_index=0
        """, revision, run_id)
        outline = json.loads(row[0]).get("structure") if row else None
        if outline is None:
            return None
        ids = compact(sorted({item["chunkId"] for item in outline["entries"]}))
        anchors = {row["id"]: row for row in self.store.all("""
            SELECT id,source_start,text FROM chunks
            WHERE source_revision_id=? AND id IN (SELECT value FROM json_each(?))
        """, revision, ids)}
        entries = []
        for item in outline["entries"]:
            chunk = anchors[item["chunkId"]]
            start, end = (item[field] - chunk["source_start"] for field in ("start", "end"))
            if 0 <= start < end <= len(chunk["text"]):
                entries.append({**{field: item[field] for field in ("id", "parentId", "origin", "needsReview", "chunkId")},
                                "start": start, "end": end, "label": chunk["text"][start:end]})
        return {"sourceRevisionId": revision, "entries": entries,
                "warnings": output.get("structureWarnings", outline["errors"])}
