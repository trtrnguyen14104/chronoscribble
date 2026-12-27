import asyncio
import base64
import errno
import hashlib
import hmac
import json
import logging
import secrets
import socket
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiohttp import web

from .backup import BackupRoutes
from .contracts import Api, AppError, DEFAULTS, ROOT, Reply, compact, match_revision, new_id, require, stamp
from .deletion import Deletion
from .diagrams import Diagrams
from .extraction import Extraction
from .model_settings import ModelSettings
from .notebook_content import NotebookContent
from .restore import RestoreRoutes
from .reviews import Reviews
from .sources import Sources
from .workspace import Workspace

LOG = logging.getLogger(__name__)
BASE = "/api/v1"
API_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
STATIC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    ),
}


def utc_now():
    return datetime.now(timezone.utc)


def secure_equals(left, right):
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


class LocalApp:
    def __init__(self, store, origin, web_root, *, vault=None):
        self.store = store
        self.origin = origin
        self.host = origin.removeprefix("http://")
        self.web_root = Path(web_root).resolve()
        self.contract = Api()
        self.bootstrap = secrets.token_urlsafe(32)
        self.bootstrap_expiry = utc_now() + timedelta(seconds=DEFAULTS["session"]["bootstrapTtlSeconds"])
        self.sessions = {}
        self.cursor_key = secrets.token_bytes(32)
        self.handlers = {
            "getHealth": lambda *_: {"coreReady": True, "appVersion": "0.1.0", "schemaVersion": 2},
            "getCapabilities": self.capabilities,
            "getPreferences": lambda *_: self.store.preferences(),
            "updatePreferences": self.update_preferences,
            "listNotebooks": self.list_notebooks,
            "createNotebook": lambda _, __, body: Reply(self.store.create_notebook(body["name"]), 201),
            "getNotebook": lambda _, p, __: self.store.notebook(p["notebookId"]),
            "updateNotebook": self.update_notebook,
        }
        self.active_uploads = set()
        self.active_writes = 0
        self.maintenance = False
        self.sources = Sources(self)
        self.deletion = Deletion(self)
        self.handlers.update({"deleteNotebook": self.deletion.notebook, "deleteSource": self.deletion.source})
        self.models = ModelSettings(self, vault=vault)
        self.extraction = Extraction(self)
        self.handlers.update(self.sources.handlers)
        self.handlers.update(self.extraction.handlers)
        self.content = NotebookContent(self)
        self.handlers.update(self.content.handlers)
        self.handlers.update(Diagrams(self).handlers)
        self.reviews = Reviews(self)
        self.handlers.update(self.reviews.handlers)
        self.handlers.update(self.models.handlers)
        self.streaming_handlers = {**self.sources.streaming_handlers, **self.models.streaming_handlers}
        self.streaming_handlers["restartStudyAnalysis"] = self.extraction.reanalyze
        backup = BackupRoutes(self)
        self.streaming_handlers.update({"createBackup": backup.create, "downloadArtifact": backup.download})
        restore = RestoreRoutes(self)
        self.streaming_handlers.update({"uploadRestoreArchive": restore.upload, "validateRestore": restore.validate,
                                        "applyRestore": restore.apply})
        declared = {operation["operationId"] for _, _, operation in self.contract.routes}
        registered = set(self.handlers) | set(self.streaming_handlers) | {"bootstrapSession"}
        if declared != registered or self.handlers.keys() & self.streaming_handlers.keys():
            raise RuntimeError(f"Runtime OpenAPI does not match handlers: {sorted(declared ^ registered)}")

    def renew_launcher(self):
        self.bootstrap = secrets.token_urlsafe(32)
        self.bootstrap_expiry = utc_now() + timedelta(seconds=DEFAULTS["session"]["bootstrapTtlSeconds"])
        self.write_launcher()

    def write_launcher(self):
        url = f"{self.origin}/#token={self.bootstrap}"
        html = ('<!doctype html><meta charset="utf-8"><title>Open Chronoscribble</title>'
                f'<meta http-equiv="refresh" content="0;url={url}"><a href="{url}">Open Chronoscribble</a>')
        pending = self.store.root / ".launch.html.tmp"
        pending.write_text(html, encoding="utf-8")
        pending.replace(self.store.root / "launch.html")

    def response(self, reply, *, revision=True):
        headers = {**API_HEADERS, **reply.headers}
        if revision and isinstance(reply.body, dict) and reply.body.get("revision"):
            headers["ETag"] = '"{}"'.format(reply.body["revision"])
        if reply.body is None:
            return web.Response(status=reply.status, headers=headers)
        return web.json_response(reply.body, status=reply.status, headers=headers, dumps=compact)

    async def handle(self, request):
        request_id = new_id()
        try:
            require(request.headers.get("Host") == self.host, 403, "HOST_FORBIDDEN", "Host is not allowed.")
            path = request.rel_url.raw_path
            if path == "/mcp":
                return self.response(Reply(status=404))
            if path != BASE and not path.startswith(f"{BASE}/"):
                return self.static_file(request)
            return await self.dispatch(request, path)
        except AppError as error:
            reply = error
        except TimeoutError:
            reply = AppError(408, "REQUEST_TIMEOUT", "The request timed out.")
        except Exception as error:
            LOG.error("Request %s failed (%s)", request_id, type(error).__name__)
            out_of_space = isinstance(error, OSError) and error.errno == errno.ENOSPC
            reply = AppError(
                507 if out_of_space else 500,
                "INSUFFICIENT_STORAGE" if out_of_space else "INTERNAL_ERROR",
                "The operation could not be completed. Your saved data has been kept.",
            )
        body = {"code": reply.code, "message": str(reply), "requestId": request_id, "retryable": reply.status >= 500}
        if reply.revision is not None:
            body["currentRevision"] = reply.revision
        return self.response(Reply(body, reply.status))

    def static_file(self, request):
        require(request.method in ("GET", "HEAD"), 405, "METHOD_NOT_ALLOWED", "Method is not allowed.")
        target = (self.web_root / (request.path.lstrip("/") or "index.html")).resolve()
        require(target.is_relative_to(self.web_root) and target.is_file(), 404,
                "NOT_FOUND", "File not found. Run npm run build to add the browser UI.")
        headers = {**STATIC_HEADERS, "Cache-Control": "no-cache"} if target.suffix == ".html" else STATIC_HEADERS
        return web.FileResponse(target, headers=headers)

    async def dispatch(self, request, path):
        mutation = request.method not in ("GET", "HEAD")
        sent_origin = request.headers.get("Origin")
        require(not sent_origin or sent_origin == self.origin, 403, "ORIGIN_FORBIDDEN", "Origin is not allowed.")
        require(not mutation or sent_origin == self.origin, 403, "ORIGIN_FORBIDDEN", "An exact Origin is required.")
        operation, params = self.contract.route(request.method, path)
        operation_id = operation["operationId"]
        if operation_id not in ("getHealth", "bootstrapSession"):
            self.session(request, mutation)
        self.validate_parameters(operation, request, params)
        body = {}
        content = operation.get("requestBody", {}).get("content", {})
        if content:
            content_type = request.headers.get("Content-Type", "").split(";", 1)[0]
            expected_type = "application/octet-stream" if "application/octet-stream" in content else "application/json"
            require(content_type == expected_type, 415, "UNSUPPORTED_MEDIA_TYPE", f"Send {expected_type}.")
            if expected_type == "application/json":
                body = await self.read_json(request, content[expected_type]["schema"])
        if "notebookId" in params:
            self.store.notebook(params["notebookId"])
        if operation_id == "bootstrapSession":
            return self.login(body)
        handler = self.handlers.get(operation_id)
        stream = self.streaming_handlers.get(operation_id)
        require(handler or stream, 422, "UNSUPPORTED_IN_PHASE", "This capability is not implemented in this milestone.")
        key = request.headers.get("Idempotency-Key")
        request_hash = hashlib.sha256(compact(body).encode("utf-8")).hexdigest()

        def invoke():
            previous = self.receipt(request, path, key, request_hash) if key else None
            if previous:
                return self.response(previous, revision=False)
            result = handler(request, params, body)
            return self.finish(operation, request, path, key, request_hash, result)

        if stream:
            upload_id = params.get("uploadId")
            require(upload_id not in self.active_uploads, 409, "UPLOAD_BUSY", "This upload is already being processed.")
            if mutation:
                require(not self.maintenance, 409, "WORKSPACE_BUSY", "The workspace is being backed up or restored.")
                self.active_writes += 1
            if upload_id:
                self.active_uploads.add(upload_id)
            try:
                return await stream(request, params, body, operation, request_hash)
            finally:
                self.active_uploads.discard(upload_id)
                if mutation:
                    self.active_writes -= 1
        if mutation:
            require(not self.maintenance, 409, "WORKSPACE_BUSY", "The workspace is being backed up or restored.")
            with self.store.transaction():
                response = invoke()
            if operation_id in ("deleteNotebook", "deleteSource"):
                self.content.clear_source_index(params["notebookId"])
                self.deletion.clean_files()
            return response
        return invoke()

    def receipt(self, request, path, key, request_hash):
        previous = self.store.one(
            "SELECT * FROM idempotency_receipts WHERE owner='local_owner' AND method=? AND path=? AND key=? AND expires_at>?",
            request.method, path, key, stamp(),
        )
        if previous is None:
            return None
        require(previous["request_hash"] == request_hash, 409, "IDEMPOTENCY_CONFLICT",
                "This retry key was used for a different request.")
        return Reply(json.loads(previous["response_json"]), previous["http_status"])

    def finish(self, operation, request, path, key, request_hash, result):
        reply = result if isinstance(result, Reply) else Reply(result)
        schema = operation["responses"].get(str(reply.status), {}).get("content", {}).get("application/json", {}).get("schema")
        if schema and not self.contract.validates(schema, reply.body):
            raise RuntimeError(f"Response violates {operation['operationId']}")
        if key and reply.status < 400:
            self.store.run(
                "INSERT OR REPLACE INTO idempotency_receipts VALUES ('local_owner',?,?,?,?,?,?,?,?)",
                request.method, path, key, request_hash, reply.status, compact(reply.body),
                stamp(), stamp(utc_now() + timedelta(hours=DEFAULTS["jobs"]["httpIdempotencyRetentionHours"])),
            )
        return self.response(reply)

    def validate_parameters(self, operation, request, params):
        for parameter in operation.get("parameters", []):
            if "$ref" in parameter:
                parameter = self.contract.spec["components"]["parameters"][parameter["$ref"].split("/")[-1]]
            name, place = parameter["name"], parameter["in"]
            value = (params if place == "path" else request.headers if place == "header" else request.query).get(name)
            if value is None:
                require(not parameter.get("required") or name == "If-Match", 400, "INVALID_REQUEST", f"Missing {name}.")
                continue
            if parameter["schema"].get("type") == "integer":
                try:
                    value = float(value.strip() or "0")
                except ValueError:
                    pass
            require(self.contract.validates(parameter["schema"], value), 400, "INVALID_REQUEST", f"Invalid {name}.")

    async def read_json(self, request, schema):
        parts = bytearray()
        async with asyncio.timeout(60):
            async for part in request.content.iter_chunked(65536):
                require(len(parts) + len(part) <= 8_100_000, 413, "PAYLOAD_TOO_LARGE", "The request is too large.")
                parts.extend(part)
        try:
            body = json.loads(parts.decode("utf-8"))
            compact(body).encode("utf-8")
        except (ValueError, OverflowError, RecursionError):
            raise AppError(400, "INVALID_REQUEST", "The JSON request is invalid.") from None
        require(self.contract.validates(schema, body), 422, "INVALID_REQUEST",
                "The request does not match the API contract.")
        if isinstance(body, dict):
            for name in ("name", "title", "text"):
                if name in body and isinstance(body[name], str):
                    require(body[name].strip(), 422, "INVALID_REQUEST", f"{name} cannot be blank.")
            if body.get("names"):
                require(all(name.strip() for name in body["names"].values()), 422,
                        "INVALID_REQUEST", "Concept names cannot be blank.")
        return body

    def session(self, request, mutation):
        cookie = request.cookies.get("app_session")
        now = utc_now()
        session = self.sessions.get(cookie)
        require(session and session[1] > now, 401, "SESSION_REQUIRED",
                "Open the launch file again to start a local session.")
        csrf, _ = session
        self.sessions[cookie] = (csrf, now + timedelta(minutes=DEFAULTS["session"]["sessionIdleMinutes"]))
        require(not mutation or secure_equals(request.headers.get("X-CSRF-Token", ""), csrf),
                403, "CSRF_FAILED", "The session could not verify this write. Relaunch the app.")

    def login(self, body):
        now = utc_now()
        require(self.bootstrap and now <= self.bootstrap_expiry and secure_equals(body["token"], self.bootstrap),
                401, "SESSION_REQUIRED", "The launcher token expired or was already used. Relaunch the application.")
        self.bootstrap = None
        cookie, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires = now + timedelta(minutes=DEFAULTS["session"]["sessionIdleMinutes"])
        self.sessions[cookie] = (csrf, expires)
        return self.response(Reply(
            {"csrfToken": csrf, "owner": "local_owner", "expiresAt": stamp(expires)},
            headers={"Set-Cookie": f"app_session={cookie}; HttpOnly; SameSite=Strict; Path=/api"},
        ))

    def page(self, items, request, **extra):
        scope = f"{request.rel_url.raw_path}?q={request.query.get('q', '')}&entityType={request.query.get('entityType', '')}"
        offset = 0
        cursor = request.query.get("cursor")
        if cursor:
            try:
                payload, signature = cursor.split(".", 1)
                if not secure_equals(self.sign(payload.encode("ascii")), signature):
                    raise ValueError
                parsed = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
                if parsed["scope"] != scope or type(parsed["offset"]) is not int or not 0 <= parsed["offset"] <= len(items):
                    raise ValueError
                offset = parsed["offset"]
            except (ValueError, KeyError, TypeError):
                raise AppError(400, "INVALID_CURSOR", "The page cursor is invalid.") from None
        limit = int(float(request.query.get("limit", DEFAULTS["api"]["defaultPageLimit"])))
        end = offset + limit
        next_cursor = None
        if end < len(items):
            payload = base64.urlsafe_b64encode(compact({"scope": scope, "offset": end}).encode()).rstrip(b"=")
            next_cursor = f"{payload.decode()}.{self.sign(payload)}"
        return {"items": items[offset:end], "nextCursor": next_cursor, **extra}

    def sign(self, payload):
        return base64.urlsafe_b64encode(hmac.digest(self.cursor_key, payload, "sha256")).rstrip(b"=").decode()

    def capabilities(self, *_):
        return {
            "phase": "P1", "localOnly": True, "sourceKinds": ["pdf", "markdown", "text", "url"],
            "quiz": False, "agentConnector": False, "paidService": False, "ocr": False,
            "runtimeAvailable": self.extraction.connection() is not None,
        }

    def update_preferences(self, request, _, body):
        current = self.store.preferences()
        match_revision(request.headers.get("If-Match"), current["revision"])
        p = {**current, **body}
        require(not p["autoCreateTopics"] or p["autoGroup"], 422,
                "INVALID_SETTINGS", "Auto-create topics requires grouping.")
        self.store.run(
            "UPDATE app_preferences SET ui_lang=?,output_lang=?,auto_analyze=?,auto_group=?,"
            "auto_create_topics=?,allow_inferred=?,revision=revision+1 WHERE id=1",
            p["uiLang"], p["outputLang"], p["autoAnalyze"], p["autoGroup"], p["autoCreateTopics"], p["allowInferred"],
        )
        return self.store.preferences()

    def list_notebooks(self, request, *_):
        notebooks = self.store.all("SELECT id FROM notebooks ORDER BY updated_at DESC,id")
        return self.page([self.store.notebook(row["id"]) for row in notebooks], request)

    def update_notebook(self, request, params, body):
        notebook = self.store.notebook(params["notebookId"])
        match_revision(request.headers.get("If-Match"), notebook["revision"])
        self.store.run(
            "UPDATE notebooks SET name=?,automation_json=?,revision=revision+1,updated_at=? WHERE id=?",
            body.get("name", notebook["name"]).strip(), compact(body.get("automation", notebook["automation"])),
            stamp(), notebook["id"],
        )
        return self.store.notebook(notebook["id"])


@asynccontextmanager
async def serve(root, port, web_root=ROOT / "dist" / "web", *, vault=None):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", port))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        store = Workspace(root)
        try:
            service = LocalApp(store, origin, web_root, vault=vault)
            service.deletion.clean_files()
            app = web.Application()
            app.cleanup_ctx.append(service.models.transport.connection_pools)
            app.router.add_route("*", "/{path:.*}", service.handle)
            runner = web.AppRunner(app, access_log=None, handler_cancellation=True)
            await runner.setup()
            worker = asyncio.create_task(service.extraction.run())
            service.extraction.worker = worker
            model_catalog = asyncio.create_task(service.models.refresh_openrouter_catalog())
            try:
                await web.SockSite(runner, listener).start()
                service.write_launcher()
                yield service
            finally:
                worker.cancel()
                model_catalog.cancel()
                try:
                    await asyncio.gather(worker, model_catalog, return_exceptions=True)
                finally:
                    await runner.cleanup()
        finally:
            store.close()
