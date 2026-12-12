import base64
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import struct
import tempfile
import sys
import unittest
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from aiohttp import ClientSession, web
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from apps.local.contracts import AppError, ROOT
from apps.local.model_settings import OPENROUTER_CATALOG_TTL, OPENROUTER_CHAT_MODELS
from apps.local.server import serve
from apps.local.sources import PDF_PARSER, chunks, normalize_source, parse_file
from apps.local.vault import seal, unseal
from apps.local.workspace import Workspace


async def request(client, app, method, path, *, expected=200, headers=None, **kwargs):
    headers = {"Origin": app.origin, **(headers or {})}
    if method == "POST":
        headers.setdefault("Idempotency-Key", str(uuid4()))
    async with client.request(method, f"{app.origin}/api/v1{path}", headers=headers, **kwargs) as response:
        body = await response.read()
        if response.status != expected:
            raise AssertionError(f"{method} {path}: expected {expected}, got {response.status}: {body!r}")
        if response.content_type == "application/json":
            body = json.loads(body)
        return body, response.headers


async def authenticate(client, app):
    launcher = (app.store.root / "launch.html").read_text(encoding="utf-8")
    token = re.search(r"#token=([A-Za-z0-9_-]+)", launcher)[1]
    body, response = await request(client, app, "POST", "/session/bootstrap", json={"token": token})
    assert response["Set-Cookie"].endswith("; HttpOnly; SameSite=Strict; Path=/api")
    await request(client, app, "POST", "/session/bootstrap", expected=401, json={"token": token})
    return {"Cookie": response["Set-Cookie"].split(";")[0], "X-CSRF-Token": body["csrfToken"]}


class LocalBackendTests(unittest.IsolatedAsyncioTestCase):
    def test_service_starts_from_source_without_node_or_build_assets(self):
        self.check_startup(with_ui=False, workspace_name="workspace")

    def test_built_bundle_starts_with_python_and_without_node_on_path(self):
        self.check_startup(with_ui=True, workspace_name=".chronoscribble-python")

    def test_service_reopens_workspace_under_previous_default_name(self):
        self.check_startup(with_ui=False, workspace_name=".omniscribe-python", existing=True)

    def check_startup(self, *, with_ui, workspace_name, existing=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / workspace_name
            if existing:
                Workspace(workspace).close()
            folders = ["apps/local", "packages/contracts"]
            if with_ui:
                folders.extend(("dist/renderer", "dist/web"))
            for relative in folders:
                shutil.copytree(ROOT / relative, root / relative, ignore=shutil.ignore_patterns("__pycache__"))
            env = {**os.environ, "PATH": "", "CHRONOSCRIBBLE_PORT": "0"}
            env.pop("CHRONOSCRIBBLE_DATA_DIR", None)
            env.pop("OMNISCRIBE_DATA_DIR", None)
            if workspace_name == "workspace":
                env["CHRONOSCRIBBLE_DATA_DIR"] = str(workspace)
            self.assertIsNone(shutil.which("node", path=env["PATH"]))
            with subprocess.Popen([sys.executable, "-m", "apps.local"], cwd=root, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as service:
                try:
                    output = service.stdout.readline()
                    self.assertTrue(output.startswith("Chronoscribble"))
                    origin = re.search(r"http://127\.0\.0\.1:\d+", output)[0]
                    self.assertTrue((workspace / "launch.html").is_file())
                    with urllib.request.urlopen(origin + "/api/v1/health", timeout=5) as response:
                        self.assertTrue(json.load(response)["coreReady"])
                    if with_ui:
                        with urllib.request.urlopen(origin, timeout=5) as response:
                            self.assertIn(b'<!doctype html>', response.read().lower())
                    else:
                        with self.assertRaises(urllib.error.HTTPError) as missing_ui:
                            urllib.request.urlopen(origin, timeout=5)
                        self.assertEqual(missing_ui.exception.code, 404)
                finally:
                    service.terminate()
                    service.communicate(timeout=10)

    def test_interrupted_restore_recovers_old_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "workspace"
            old = Workspace(root)
            with old.transaction():
                notebook = old.create_notebook("Trước khi khôi phục")
            old.close()
            rollback = root.with_name(root.name + ".rollback-test")
            root.rename(rollback)
            root.mkdir()
            exited = subprocess.Popen([sys.executable, "-c", "pass"])
            exited.wait(timeout=10)
            journal = root.with_name(root.name + ".restore-switch.json")
            journal.write_text(json.dumps({"rollback": str(rollback), "pid": exited.pid}), encoding="utf-8")
            recovered = Workspace(root)
            try:
                self.assertEqual(recovered.notebook(notebook["id"]), notebook)
                self.assertFalse(journal.exists())
                self.assertEqual(len(list(root.parent.glob("workspace.interrupted-*"))), 1)
            finally:
                recovered.close()

    async def test_session_boundary_and_notebook_retries(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                await request(client, app, "GET", "/health")
                await request(client, app, "GET", "/notebooks", expected=401)
                await request(client, app, "GET", "/health", expected=403, headers={"Host": "example.invalid"})
                await request(client, app, "GET", "/health", expected=403, headers={"Origin": "https://example.invalid"})
                with self.assertRaisesRegex(AppError, "already open"):
                    Workspace(root)
                auth = await authenticate(client, app)
                preferences, _ = await request(client, app, "GET", "/settings/preferences", headers=auth)
                self.assertEqual(preferences["uiLang"], "en")
                self.assertEqual(preferences["outputLang"], "auto")
                await request(client, app, "POST", "/notebooks", expected=403, json={"name": "abc"},
                              headers={**auth, "X-CSRF-Token": ""})
                key = {**auth, "Idempotency-Key": str(uuid4())}
                first, response = await request(client, app, "POST", "/notebooks", expected=201,
                                                json={"name": "Mạng máy tính"}, headers=key)
                self.assertEqual(response["ETag"], '"1"')
                retry, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                         json={"name": "Mạng máy tính"}, headers=key)
                self.assertEqual(first, retry)
                await request(client, app, "POST", "/notebooks", expected=409, json={"name": "Different"}, headers=key)
                await request(client, app, "POST", "/notebooks", expected=201, json={"name": "Second"}, headers=auth)
                page, _ = await request(client, app, "GET", "/notebooks?limit=1", headers=auth)
                next_page, _ = await request(client, app, "GET", f"/notebooks?limit=1&cursor={page['nextCursor']}", headers=auth)
                self.assertNotEqual(page["items"][0]["id"], next_page["items"][0]["id"])
                path = f"/notebooks/{first['id']}"
                await request(client, app, "PATCH", path, expected=428, json={"name": "Updated"}, headers=auth)
                updated, _ = await request(client, app, "PATCH", path, json={"name": "Updated"},
                                           headers={**auth, "If-Match": '"1"'})
                self.assertEqual(updated["revision"], 2)
                await request(client, app, "PATCH", path, expected=409, json={"name": "Again"},
                              headers={**auth, "If-Match": '"1"'})
            with closing(sqlite3.connect(Path(root) / "workspace.sqlite")) as db:
                self.assertIsNone(db.execute("SELECT value FROM app_meta WHERE key='active_service'").fetchone())

    async def test_every_published_route_is_served_and_requires_the_local_session(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                for path, methods in app.contract.spec["paths"].items():
                    for method, operation in methods.items():
                        if operation["operationId"] in ("getHealth", "bootstrapSession"):
                            continue
                        sample = re.sub(r"\{\w+\}", str(uuid4()), path)
                        error, _ = await request(client, app, method.upper(), sample, expected=401)
                        self.assertIn(error["code"], {"SESSION_REQUIRED", "INVALID_SESSION"})

    async def test_import_preserves_bytes_and_unicode_and_separates_notebooks(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            json={"name": "Sources"}, headers=auth)
                other, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                         json={"name": "Other"}, headers=auth)
                prefix = f"/notebooks/{notebook['id']}"
                raw = "MQTT không là HTTP.\r\n😀 Đăng ký."
                fixture = {"title": "MQTT", "kind": "text", "text": raw, "topicIds": []}
                added, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202,
                                         json=fixture, headers=auth)
                duplicate, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202,
                                             json=fixture, headers=auth)
                self.assertEqual(added["source"]["id"], duplicate["source"]["id"])
                self.assertEqual(added["job"]["state"], "succeeded")
                source = added["source"]
                await request(client, app, "GET", f"/notebooks/{other['id']}/sources/{source['id']}",
                              expected=404, headers=auth)
                revision = f"{prefix}/sources/{source['id']}/revisions/{source['activeRevisionId']}"
                page, _ = await request(client, app, "GET", f"{revision}/chunks", headers=auth)
                chunk = page["items"][0]
                self.assertEqual(chunk["text"], "MQTT không là HTTP.\n😀 Đăng ký.")
                self.assertEqual(chunk["sourceEnd"], len(chunk["text"]))
                original, _ = await request(client, app, "GET", f"{revision}/content", headers=auth)
                self.assertEqual(original, raw.encode())
                self.assertEqual(app.store.one("SELECT COUNT(*) FROM jobs WHERE kind='extract'")[0], 0)
                concept, _ = await request(client, app, "POST", f"{prefix}/concepts", expected=201, headers=auth, json={
                    "names": {"vi": "MQTT"}, "userNote": "", "contentStatus": "mentioned_only",
                    "mention": {"chunkId": chunk["id"], "start": 0, "end": 4},
                })
                evidence_id = concept["mentionEvidenceIds"][0]
                evidence_path = f"{prefix}/evidence/{evidence_id}"
                evidence, _ = await request(client, app, "GET", evidence_path, headers=auth)
                self.assertEqual(evidence["quote"], "MQTT")
                evidence, _ = await request(
                    client, app, "POST", f"{evidence_path}/review", json={"decision": "accepted"},
                    headers={**auth, "If-Match": f'"{evidence["revision"]}"'},
                )
                self.assertEqual(evidence["reviewStatus"], "accepted")
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                reopened, _ = await request(client, app, "GET", evidence_path, headers=auth)
                self.assertEqual(reopened, evidence)

    async def test_staged_upload_retries_and_checksum(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            json={"name": "Uploads"}, headers=auth)
                raw = "Dữ liệu từ Markdown 😀".encode()
                sha = hashlib.sha256(raw).hexdigest()
                prefix = f"/notebooks/{notebook['id']}/uploads"
                upload, _ = await request(client, app, "POST", prefix, expected=201, json={
                    "fileName": "source.md", "mediaType": "text/markdown", "byteSize": len(raw), "sha256": sha,
                }, headers=auth)
                path = f"{prefix}/{upload['id']}"
                await request(client, app, "PUT", f"{path}/content", data=raw, headers=auth)
                await request(client, app, "POST", f"{path}/finalize", expected=422,
                              json={"sha256": "0" * 64}, headers=auth)
                added, _ = await request(client, app, "POST", f"{path}/finalize", expected=202,
                                         json={"sha256": sha}, headers=auth)
                replayed, _ = await request(client, app, "POST", f"{path}/finalize", expected=202,
                                            json={"sha256": sha}, headers=auth)
                self.assertEqual(added, replayed)
                self.assertEqual(added["source"]["kind"], "markdown")

    async def test_delete_source_and_notebooks_keeps_shared_bytes_until_last_reference(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                paths, imported = [], []
                raw = b"Private passage with a shared original."
                text = {"title": "Shared", "kind": "text", "text": raw.decode(), "topicIds": []}
                for name in ("Delete first", "Keep until later"):
                    notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                                json={"name": name}, headers=auth)
                    paths.append(f"/notebooks/{notebook['id']}")
                    added, _ = await request(client, app, "POST", f"{paths[-1]}/sources", expected=202,
                                             json=text, headers=auth)
                    imported.append(added["source"])
                first, other = paths
                source, shared = imported
                source_path = f"{first}/sources/{source['id']}"
                revision_path = f"{source_path}/revisions/{source['activeRevisionId']}"
                blob = Path(root) / "blobs" / hashlib.sha256(raw).hexdigest()
                self.assertTrue(blob.is_file())
                chunks, _ = await request(client, app, "GET", f"{revision_path}/chunks", headers=auth)
                note, _ = await request(client, app, "POST", f"{first}/concepts", expected=201, headers=auth, json={
                    "names": {"en": "Private"}, "userNote": "Keep my own note.", "contentStatus": "mentioned_only",
                    "mention": {"chunkId": chunks["items"][0]["id"], "start": 0, "end": 7},
                })
                topic, _ = await request(client, app, "POST", f"{first}/topics", expected=201, headers=auth, json={
                    "name": "Collection", "sourceIds": [source["id"]], "conceptIds": [note["id"]],
                })
                revision = {**auth, "If-Match": '"1"'}
                await request(client, app, "DELETE", source_path, headers={**revision, "X-CSRF-Token": "wrong"},
                              expected=403)
                await request(client, app, "DELETE", source_path, headers=auth, expected=428)
                await request(client, app, "DELETE", source_path, headers={**auth, "If-Match": '"99"'}, expected=409)
                await request(client, app, "DELETE", f"{other}/sources/{source['id']}", headers=revision, expected=404)
                job_id = app.sources.new_job("extract", source["notebookId"], {"sourceId": source["id"]})
                error, _ = await request(client, app, "DELETE", source_path, headers=revision, expected=409)
                self.assertEqual(error["code"], "DELETION_BUSY")
                await request(client, app, "POST", f"/jobs/{job_id}/cancel", headers=auth, json={})
                await request(client, app, "DELETE", source_path, headers=revision, expected=204)
                for path in (source_path, f"{revision_path}/content", f"/jobs/{job_id}",
                             f"{first}/evidence/{note['mentionEvidenceIds'][0]}"):
                    await request(client, app, "GET", path, headers=auth, expected=404)
                note, _ = await request(client, app, "GET", f"{first}/concepts/{note['id']}", headers=auth)
                self.assertEqual(note["userNote"], "Keep my own note.")
                self.assertEqual(note["mentionEvidenceIds"], [])
                search, _ = await request(client, app, "GET", f"{first}/search?q=passage", headers=auth)
                self.assertEqual(search["items"], [])
                topic, _ = await request(client, app, "GET", f"{first}/topics/{topic['id']}", headers=auth)
                self.assertEqual(topic["sourceIds"], [])
                self.assertEqual(topic["conceptIds"], [note["id"]])
                self.assertEqual(blob.read_bytes(), raw)
                shared_path = f"{other}/sources/{shared['id']}/revisions/{shared['activeRevisionId']}/content"
                staged, _ = await request(client, app, "POST", f"{first}/uploads", expected=201, headers=auth, json={
                    "fileName": "draft.txt", "byteSize": len(raw), "mediaType": "text/plain",
                })
                await request(client, app, "PUT", f"{first}/uploads/{staged['id']}/content", headers=auth, data=raw)
                stage_path = Path(root) / "staging" / staged["id"]
                self.assertTrue(stage_path.is_file())
                for path in paths:
                    if path == other:
                        original, _ = await request(client, app, "GET", shared_path, headers=auth)
                        self.assertEqual(original, raw)
                    _, response = await request(client, app, "GET", path, headers=auth)
                    await request(client, app, "DELETE", path, headers={**auth, "If-Match": response["ETag"]},
                                  expected=204)
                    await request(client, app, "GET", path, headers=auth, expected=404)
                self.assertFalse(stage_path.exists())
                self.assertFalse(blob.exists())
                self.assertEqual(app.store.all("PRAGMA foreign_key_check"), [])

    async def test_graph_reads_notes_topics_and_search(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            json={"name": "Đồ thị"}, headers=auth)
                notebook_id = notebook["id"]
                prefix = f"/notebooks/{notebook_id}"
                note, _ = await request(client, app, "POST", f"{prefix}/concepts", expected=201,
                                         json={"names": {"vi": "Đăng ký"}, "userNote": "MQTT",
                                               "contentStatus": "mentioned_only"}, headers=auth)
                topic, _ = await request(client, app, "POST", f"{prefix}/topics", expected=201,
                                          json={"name": "Mạng", "sourceIds": [], "conceptIds": [note["id"]]}, headers=auth)
                search, _ = await request(client, app, "GET", f"{prefix}/search?q=dang+ky", headers=auth)
                self.assertEqual(search["items"][0]["id"], note["id"])
                path = f"/notebooks/{notebook_id}/graph/projection"
                query = f"?kind=topic&id={topic['id']}&depth=all"
                projection, _ = await request(client, app, "GET", path + query, headers=auth)
                self.assertIn(note["id"], [node["id"] for node in projection["nodes"]])
                self.assertEqual(projection["focusId"], topic["id"])

    async def test_source_index_preserves_literal_matches_and_follows_source_changes(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Search"})
                other, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                         headers=auth, json={"name": "Other notebook"})
                prefix = f"/notebooks/{notebook['id']}"

                async def add(title, text):
                    result, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202,
                                              headers=auth, json={"title": title, "kind": "text",
                                                                  "text": text, "topicIds": []})
                    return result["source"]

                async def search(term, scope=prefix):
                    params = urlencode({"q": term, "entityType": "source"})
                    page, _ = await request(client, app, "GET", f"{scope}/search?{params}", headers=auth)
                    self.assertEqual(page["graphRevision"], page["indexGraphRevision"])
                    return {item["id"] for item in page["items"]}

                source = await add("Fixture", 'Đăng ký MQTT cho thiết bị C++ và C#. "QoS" dùng trong ví dụ.')
                for term in ("dang ky", "Đăng ký", 'C++', 'C#', '"QoS"', 'ang ky'):
                    self.assertEqual(await search(term), {source["id"]})
                self.assertEqual(await search('c# OR "qos"'), set())
                self.assertEqual(await search("C++", f"/notebooks/{other['id']}"), set())
                self.assertEqual(await search("mới nhập"), set())
                new_source = await add("Second source", "Tài liệu mới nhập")
                self.assertEqual(await search("moi nhap"), {new_source["id"]})
                await request(client, app, "DELETE", f"{prefix}/sources/{new_source['id']}", expected=204,
                              headers={**auth, "If-Match": f'"{new_source["revision"]}"'})
                self.assertIsNone(app.store.one("SELECT 1 FROM temp.sqlite_schema WHERE name='source_search'"))
                self.assertEqual(await search("moi nhap"), set())
                self.assertEqual(await search("dang ky"), {source["id"]})

    async def test_search_uses_scan_without_fts_and_finds_accepted_aliases(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Search fallback"})
                prefix = f"/notebooks/{notebook['id']}"
                added, _ = await request(client, app, "POST", f"{prefix}/sources", expected=202,
                                         headers=auth, json={"title": "Mạng", "text": "Đăng ký C++",
                                                             "kind": "text", "topicIds": []})
                concept, _ = await request(client, app, "POST", f"{prefix}/concepts", expected=201,
                                           headers=auth, json={"names": {"en": "Publish/Subscribe"},
                                                               "userNote": "", "contentStatus": "mentioned_only"})
                for alias, accepted in (("Pub/Sub", 1), ("Unreviewed alias", 0)):
                    app.store.run("INSERT INTO concept_aliases VALUES (?,?,?,?,?,'extracted',?)",
                                  str(uuid4()), notebook["id"], concept["id"], alias, "en", accepted)
                run = app.store.run

                def without_fts(sql, *parameters):
                    if sql.startswith("CREATE VIRTUAL TABLE temp.source_search"):
                        raise sqlite3.OperationalError("no such module: fts5")
                    return run(sql, *parameters)

                with patch.object(app.store, "run", without_fts):
                    page, _ = await request(client, app, "GET", f"{prefix}/search?q=dang+ky", headers=auth)
                self.assertEqual([item["id"] for item in page["items"]], [added["source"]["id"]])
                alias, _ = await request(client, app, "GET", f"{prefix}/search?q=Pub%2FSub&entityType=concept",
                                         headers=auth)
                self.assertEqual(alias["items"][0]["id"], concept["id"])
                self.assertEqual(alias["items"][0]["title"], "Publish/Subscribe")
                pending, _ = await request(client, app, "GET", f"{prefix}/search?q=Unreviewed+alias", headers=auth)
                self.assertEqual(pending["items"], [])

    async def test_empty_upload_explains_why_it_was_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Empty upload"})
                error, _ = await request(client, app, "POST", f"/notebooks/{notebook['id']}/uploads", expected=422,
                                         headers=auth, json={"fileName": "empty.txt", "mediaType": "text/plain",
                                                             "byteSize": 0})
                self.assertEqual(error["code"], "INVALID_DOCUMENT")
                self.assertEqual(error["message"], "The document is empty.")
                self.assertIsNone(app.store.one("SELECT 1 FROM uploads"))

    async def test_diagram_projections_and_export(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                created, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                           json={"name": "Sơ đồ"}, headers=auth)
                notebook = created["id"]
                notebook_path = f"/notebooks/{notebook}"
                sources, concepts = [], []
                for name in ("MQTT", "Broker"):
                    added, _ = await request(client, app, "POST", f"{notebook_path}/sources",
                                             expected=202, headers=auth, json={
                        "title": name, "text": f"{name} minh họa.", "kind": "text", "topicIds": [],
                    })
                    source_item = added["source"]
                    sources.append(source_item)
                    revision = source_item["activeRevisionId"]
                    chunks, _ = await request(
                        client, app, "GET",
                        f"{notebook_path}/sources/{source_item['id']}/revisions/{revision}/chunks",
                        headers=auth,
                    )
                    concept, _ = await request(client, app, "POST", f"{notebook_path}/concepts",
                                               expected=201, headers=auth, json={
                        "names": {"en": name}, "userNote": "", "contentStatus": "mentioned_only",
                        "mention": {"chunkId": chunks["items"][0]["id"], "start": 0, "end": len(name)},
                    })
                    concepts.append(concept["id"])
                    # Represent a saved extraction for source scopes with existing coverage.
                    with app.store.transaction():
                        job_id = app.sources.new_job("extract", notebook, {
                            "provider": "connected", "sourceId": source_item["id"], "revisionId": revision,
                        })
                        draft = {"sourceRevisionIds": [revision], "complete": True}
                        app.store.run(
                            "INSERT INTO extraction_drafts VALUES (?,?,?,?)",
                            job_id, notebook, app.store.notebook(notebook)["graphRevision"], json.dumps(draft),
                        )
                        app.sources.finish_job(job_id, {"kind": "extraction"})
                first, later = sources
                topic, _ = await request(client, app, "POST", f"{notebook_path}/topics",
                                         expected=201, headers=auth, json={
                    "name": "Giao thức", "sourceIds": [first["id"]], "conceptIds": [concepts[0]],
                })
                prefix = f"/notebooks/{notebook}/diagrams"
                graph = app.store.notebook(notebook)["graphRevision"]
                scopes = [
                    ({"kind": "source", "sourceId": later["id"]}, concepts[1:]),
                    ({"kind": "source", "sourceId": first["id"]}, concepts[:1]),
                    ({"kind": "sources", "sourceIds": [first["id"], later["id"]]}, concepts),
                    ({"kind": "topic", "topicId": topic["id"], "includeDescendants": False}, concepts[:1]),
                    ({"kind": "selection", "conceptIds": concepts, "relationIds": []}, concepts),
                ]
                for scope, expected_nodes in scopes:
                    generated, _ = await request(client, app, "POST", prefix, expected=202, headers=auth, json={
                        "name": "Sơ đồ", "scope": scope, "template": "concept_map", "displayLang": "vi",
                        "inputGraphRevision": graph,
                    })
                    self.assertEqual(generated["diagram"]["status"], "ready")
                    result, _ = await request(client, app, "GET", f"/jobs/{generated['job']['id']}/result",
                                              headers=auth)
                    if scope.get("sourceId") == later["id"]:
                        independent_diagram = generated["diagram"]["id"]
                    self.assertCountEqual(
                        [node["conceptId"] for node in result["version"]["scene"]["nodes"]], expected_nodes,
                    )
                diagram = generated["diagram"]["id"]
                version, _ = await request(client, app, "GET", f"/jobs/{generated['job']['id']}/result", headers=auth)
                version = version["version"]
                version["scene"]["nodes"][0].update({"label": "Tiếng Việt <script>", "height": 420})
                updated, _ = await request(client, app, "POST", f"{prefix}/{diagram}/versions", expected=201,
                                           headers={**auth, "If-Match": f'"{generated["diagram"]["revision"]}"'}, json={
                    "scene": version["scene"], "inputGraphRevision": version["inputGraphRevision"],
                    "sourceRevisionIds": version["sourceRevisionIds"],
                })
                exported = []
                for format_name in ("svg", "png"):
                    job, _ = await request(client, app, "POST", f"{prefix}/{diagram}/exports", expected=202,
                                           headers=auth, json={"diagramVersionId": updated["id"], "format": format_name,
                                                               "scale": 1, "background": "white"})
                    result, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                    exported.append(result["artifact"]["id"])
                    artifact, _ = await request(client, app, "GET", f"/artifacts/{result['artifact']['id']}/content",
                                                headers=auth)
                    if format_name == "svg":
                        self.assertIn("Tiếng Việt &lt;script&gt;".encode(), artifact)
                        self.assertNotIn(b"<script>", artifact)
                    else:
                        self.assertEqual(artifact[:8], b"\x89PNG\r\n\x1a\n")
                        self.assertGreater(struct.unpack_from(">I", artifact, 16)[0], 300)
                metadata, _ = await request(client, app, "GET", f"{prefix}/{diagram}", headers=auth)
                self.assertEqual(metadata["status"], "ready")
                await request(client, app, "DELETE", f"{notebook_path}/sources/{first['id']}",
                              headers={**auth, "If-Match": '"1"'}, expected=204)
                metadata, _ = await request(client, app, "GET", f"{prefix}/{diagram}", headers=auth)
                self.assertEqual(metadata["status"], "redacted")
                surviving, _ = await request(client, app, "GET", f"{prefix}/{independent_diagram}", headers=auth)
                self.assertEqual(surviving["status"], "ready")
                versions, _ = await request(client, app, "GET", f"{prefix}/{diagram}/versions", headers=auth)
                self.assertEqual(versions["items"], [])
                for artifact_id in exported:
                    await request(client, app, "GET", f"/artifacts/{artifact_id}/content", expected=404, headers=auth)
                    self.assertFalse((Path(root) / "artifacts" / artifact_id).exists())

    async def test_python_pdf_worker_reads_text_and_rejects_no_text_layer(self):
        fixtures = ROOT / "tests" / "fixtures"
        selectable = fixtures / "selectable-text.pdf"
        self.assertEqual(await parse_file(selectable, selectable.read_bytes(), "pdf"),
                         ("MQTT", PDF_PARSER, [{"start": 0, "end": 4, "page": 1}]))
        blank = fixtures / "blank-page.pdf"
        with self.assertRaises(AppError) as error:
            await parse_file(blank, blank.read_bytes(), "pdf")
        self.assertEqual(error.exception.code, "SOURCE_NEEDS_OCR")

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "malformed.pdf"
            data = b"%PDF-1.4\ninvalid"
            path.write_bytes(data)
            with self.assertRaises(AppError) as error:
                await parse_file(path, data, "pdf")
            self.assertEqual(error.exception.code, "INVALID_DOCUMENT")

    async def test_ruled_pdf_preserves_rows_across_pages_and_reimports_as_new_revision(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "table.pdf"
            writer = PdfWriter()
            for number, values in enumerate(([("1xx", "Informational"), ("2xx", "Success")],
                                             [("3xx", "Redirection"), ("4xx", "Client error")]), 1):
                page = writer.add_blank_page(width=400, height=400)
                font = DictionaryObject({NameObject("/Subtype"): NameObject("/Type1"),
                                         NameObject("/BaseFont"): NameObject("/Helvetica")})
                page[NameObject("/Resources")] = DictionaryObject({
                    NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
                })
                stream = DecodedStreamObject()
                commands = [f"BT /F1 8 Tf 20 12 Td (Page {number}) Tj ET"]
                for y, (group, meaning) in zip((310, 280, 250), [("Group", "Meaning"), *values]):
                    commands.extend((f"BT /F1 10 Tf 30 {y} Td ({group}) Tj ET",
                                     f"BT /F1 10 Tf 120 {y} Td ({meaning}) Tj ET"))
                commands += [f"20 {y} m 360 {y} l S" for y in (330, 300, 270, 240)]
                commands += [f"{x} 240 m {x} 330 l S" for x in (20, 110, 360)]
                stream.set_data("\n".join(commands).encode())
                page[NameObject("/Contents")] = stream
            writer.write(path)
            data = path.read_bytes()
            text, parser, locations = await parse_file(path, data, "pdf")
            self.assertEqual(text, "| Group | Meaning |\n| --- | --- |\n| 1xx | Informational |\n"
                                   "| 2xx | Success |\n| 3xx | Redirection |\n| 4xx | Client error |")
            self.assertEqual(parser, PDF_PARSER)
            redirection = next(item for item in locations if text[item["start"]:item["end"]] == "Redirection")
            self.assertEqual(redirection["page"], 2)
            self.assertEqual(redirection["box"], [110.0, 270.0, 360.0, 300.0])

            async with serve(Path(root) / "workspace", 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "PDF test"})
                prefix = f"/notebooks/{notebook['id']}"

                async def upload():
                    created, _ = await request(client, app, "POST", f"{prefix}/uploads", expected=201, headers=auth,
                                               json={"fileName": path.name, "mediaType": "application/pdf",
                                                     "byteSize": len(data)})
                    uri = f"{prefix}/uploads/{created['id']}"
                    await request(client, app, "PUT", f"{uri}/content", headers=auth, data=data)
                    finished, _ = await request(client, app, "POST", f"{uri}/finalize", expected=202,
                                                headers=auth, json={})
                    return finished["source"]

                first = await upload()
                app.store.run("UPDATE source_revisions SET parser_version=? WHERE id=?",
                              "pypdf-nfc-lf-v1", first["activeRevisionId"])
                updated = await upload()
                self.assertEqual(first["id"], updated["id"])
                self.assertNotEqual(first["activeRevisionId"], updated["activeRevisionId"])
                self.assertEqual(await upload(), updated)
                for source in (first, updated):
                    uri = f"{prefix}/sources/{source['id']}/revisions/{source['activeRevisionId']}/chunks"
                    items, _ = await request(client, app, "GET", uri, headers=auth)
                    self.assertEqual(items["items"][0]["text"], text)

    async def test_pdf_decomposed_accents_use_normalized_offsets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "decomposed.pdf"
            writer = PdfWriter()
            page = writer.add_blank_page(width=400, height=400)
            unicode_map = DecodedStreamObject()
            unicode_map.set_data(b"""begincmap
1 begincodespacerange
<00> <FF>
endcodespacerange
3 beginbfchar
<48> <0048>
<6F> <006F0323>
<63> <0063>
endbfchar
endcmap""")
            font = DictionaryObject({NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica"),
                                     NameObject("/ToUnicode"): unicode_map})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            })
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 30 300 Td (Hoc) Tj ET")
            page[NameObject("/Contents")] = stream
            writer.write(path)
            text, _, locations = await parse_file(path, path.read_bytes(), "pdf")
            self.assertEqual(text, "Học")
            self.assertEqual(locations, [{"start": 0, "end": 3, "page": 1}])

    def test_structured_pdf_chunks_group_sections_and_keep_rows_intact(self):
        sections = ["## Methods\n\n" + ("| Method | Use |\n| --- | --- |\n" + "| GET | Read |\n" * 230),
                    "## Status codes\n\n| 2xx | Success |"]
        text = "\n".join(sections)
        parts = list(chunks(text, structured=True))
        self.assertEqual("".join(part for _, _, part in parts), text)
        self.assertTrue(all(text[start:end] == part and len(part) <= 3200 for start, end, part in parts))
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[0][2].endswith("| GET | Read |\n"))
        self.assertTrue(parts[1][2].startswith("| GET | Read |"))
        self.assertTrue(parts[-1][2].endswith(sections[-1]))
        self.assertEqual(len(list(chunks("## One\n\nFirst.\n\n## Two\n\nSecond.", structured=True))), 1)

    def test_flattened_paste_recovers_heading_and_labeled_list_boundaries(self):
        raw = ("Intro.1. Hybrid Search (Tìm kiếm kết hợp)Hybrid Search combines two methods:"
               "Sparse Retrieval (Tìm kiếm từ khóa - Lexical): BM25."
               "Ưu điểm: Exact matches.Dense Retrieval (Tìm kiếm ngữ nghĩa - Semantic): Embeddings."
               "2. Rerank (Xếp hạng lại)Cross-Encoder scores results.")
        clean = normalize_source(raw)
        self.assertIn("\n\n## 1. Hybrid Search (Tìm kiếm kết hợp)\n\n", clean)
        self.assertIn("\n\n- **Sparse Retrieval (Tìm kiếm từ khóa - Lexical):** BM25.\n  - **Ưu điểm:**", clean)
        self.assertIn("\n\n- **Dense Retrieval (Tìm kiếm ngữ nghĩa - Semantic):** Embeddings.", clean)
        self.assertIn("\n\n## 2. Rerank (Xếp hạng lại)\n\n", clean)
        self.assertEqual(normalize_source(clean), clean)

    async def test_compatible_probe_and_consent_with_local_provider(self):
        payloads = []
        discoveries = []

        async def complete(request):
            body = await request.json()
            payloads.append(body)
            format_data = body.get("response_format")
            if format_data:
                marker = format_data["json_schema"]["schema"]["properties"]["marker"]["enum"][0]
                text = json.dumps({"marker": marker})
            else:
                text = "Chronoscribble"
            return web.json_response({"choices": [{"finish_reason": "stop", "message": {"content": text}}]})

        async def models(request):
            discoveries.append(request.headers.get("Authorization"))
            if len(discoveries) == 1:
                return web.json_response({"data": [{"id": "fixture"}, {"id": "fixture"}, {"id": "bad id"}]})
            if len(discoveries) == 2:
                return web.json_response({"data": []})
            return web.Response(status=503)

        provider = web.Application()
        provider.router.add_post("/v1/chat/completions", complete)
        provider.router.add_get("/v1/models", models)
        runner = web.AppRunner(provider)
        await runner.setup()
        try:
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            endpoint = f"http://localhost:{runner.addresses[0][1]}"
            with tempfile.TemporaryDirectory() as root:
                async with serve(root, 0) as app, ClientSession() as client:
                    auth = await authenticate(client, app)
                    path = "/settings/model"
                    fixture = {"provider": "openai_compatible", "model": "fixture", "preset": "ollama",
                               "baseUrl": endpoint, "allowInsecure": False, "useJev": False, "autoAnalyze": False}
                    discovery = {field: fixture[field] for field in ("preset", "baseUrl", "allowInsecure")}
                    live, _ = await request(client, app, "POST", f"{path}/models", json=discovery, headers=auth)
                    self.assertEqual(live, {"models": ["fixture"], "source": "live"})
                    cached, _ = await request(client, app, "POST", f"{path}/models", headers=auth,
                                              json={**discovery, "baseUrl": endpoint + "/v1"})
                    self.assertEqual(cached, live)
                    self.assertEqual(discoveries, [None])
                    empty, _ = await request(client, app, "POST", f"{path}/models", headers=auth,
                                             json={**discovery, "refresh": True, "apiKey": "fixture-token"})
                    self.assertEqual(empty, {"models": [], "source": "live"})
                    fallback, _ = await request(client, app, "POST", f"{path}/models", headers=auth,
                                                json={**discovery, "refresh": True})
                    self.assertEqual(fallback["source"], "fallback")
                    self.assertIn("qwen3.5:9b", fallback["models"])
                    self.assertEqual(discoveries, [None, "Bearer fixture-token", None])
                    settings, _ = await request(client, app, "GET", path, headers=auth)
                    auth["If-Match"] = '"{}"'.format(settings["revision"])
                    await request(client, app, "PATCH", path, expected=422, headers=auth,
                                  json={**fixture, "autoAnalyze": True})
                    saved, _ = await request(client, app, "PATCH", path, json=fixture, headers=auth)
                    self.assertFalse(saved["verified"])
                    probe, _ = await request(client, app, "POST", f"{path}/test", headers=auth)
                    self.assertEqual(probe["schemaSupport"], "supported")
                    self.assertEqual(len(payloads), 1)
                    self.assertEqual(payloads[0]["reasoning_effort"], "none")
                    self.assertEqual(payloads[0]["max_tokens"], 512)
                    auth["If-Match"] = '"{}"'.format(saved["revision"])
                    consent, _ = await request(client, app, "PATCH", path, headers=auth,
                                               json={**fixture, "autoAnalyze": True})
                    self.assertTrue(consent["verified"])
                    self.assertTrue(consent["autoAnalyze"])
        finally:
            await runner.cleanup()

    async def test_remote_probe_falls_back_with_short_budgets_and_keeps_jev_result(self):
        def completion(content):
            return {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}

        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                path = "/settings/model"
                old, _ = await request(client, app, "GET", path, headers=auth)
                await request(client, app, "PATCH", path, headers={**auth, "If-Match": f'"{old["revision"]}"'},
                              json={"provider": "openai_compatible", "preset": "openrouter",
                                    "baseUrl": "https://openrouter.ai/api/v1", "model": "qwen/qwen3.5-35b-a3b",
                                    "apiKey": "test-only", "allowInsecure": False,
                                    "useJev": True, "jevKey": "fixture-jev", "autoAnalyze": False})
                responses = [AppError(504, "MODEL_TIMEOUT", "Test timeout."), completion("Chronoscribble"),
                             {"answers": {"check": {"noul": 1}}}]
                with patch.object(app.models, "provider_request", new=AsyncMock(side_effect=responses)) as provider:
                    result, _ = await request(client, app, "POST", f"{path}/test", headers=auth)
                self.assertEqual(result["schemaSupport"], "unknown")
                self.assertEqual(result["classifier"], "jev")
                self.assertEqual([call.kwargs["timeout"] for call in provider.await_args_list], [8, 10, 5])
                probes = [call.args[2] for call in provider.await_args_list[:2]]
                self.assertTrue(all(p["max_tokens"] == 512 and p["reasoning"] == {"effort": "none"} for p in probes))
                self.assertIn("response_format", probes[0])
                self.assertNotIn("response_format", probes[1])

    async def test_native_model_discovery_uses_provider_auth_and_inference_ids(self):
        with tempfile.TemporaryDirectory() as root:
            async with serve(root, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                path = "/settings/model/models"
                fallback, _ = await request(client, app, "POST", path, headers=auth, json={"provider": "openai"})
                self.assertEqual(fallback["source"], "fallback")
                self.assertTrue(fallback["models"])
                await request(client, app, "POST", path, headers=auth, expected=422,
                              json={"provider": "openai", "baseUrl": "http://localhost:11434", "apiKey": "fixture"})
                result = {"models": [
                    {"name": "models/gemini-fixture", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/embedding-fixture", "supportedGenerationMethods": ["embedContent"]},
                ]}
                with patch.object(app.models, "provider_request", return_value=result) as provider:
                    live, _ = await request(client, app, "POST", path, headers=auth,
                                            json={"provider": "gemini", "apiKey": "fixture"})
                    provider.assert_awaited_once_with(
                        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=500",
                        {"x-goog-api-key": "fixture"}, timeout=5, loopback=False)
                self.assertEqual(live, {"models": ["gemini-fixture"], "source": "live"})

    async def test_openrouter_free_catalog_refreshes_daily_and_survives_restart(self):
        payload = {"preset": "openrouter", "baseUrl": "https://openrouter.ai/api/v1", "allowInsecure": False}
        path = "/settings/model/models"
        results = {"data": [
            {"id": "author/chat:free", "architecture": {"output_modalities": ["text"]}},
            {"id": "author/paid", "architecture": {"output_modalities": ["text"]}},
            {"id": "author/embedding:free", "architecture": {"output_modalities": ["embeddings"]}},
            {"id": "scaledown/toolcall:free", "architecture": {"output_modalities": ["text"]}},
        ]}
        expected = {"models": ["openrouter/free", "author/chat:free"], "source": "live"}
        with tempfile.TemporaryDirectory() as root:
            with patch("apps.local.model_settings.time", return_value=1000):
                async with serve(root, 0) as app, ClientSession() as client:
                    auth = await authenticate(client, app)
                    with patch.object(app.models, "provider_request", return_value=results) as fetch:
                        first, _ = await request(client, app, "POST", path, headers=auth, json=payload)
                        self.assertEqual(first, expected)
                        fetch.assert_awaited_once_with(OPENROUTER_CHAT_MODELS, {}, timeout=5, loopback=False)

            with patch("apps.local.model_settings.time", return_value=1000 + OPENROUTER_CATALOG_TTL - 1) as clock:
                async with serve(root, 0) as app, ClientSession() as client:
                    auth = await authenticate(client, app)
                    with patch.object(app.models, "provider_request", side_effect=AppError(502, "MODEL_NETWORK", "Offline")) as fetch:
                        before_expiry, _ = await request(client, app, "POST", path, headers=auth, json=payload)
                        self.assertEqual(before_expiry, expected)
                        fetch.assert_not_awaited()
                        clock.return_value += 1
                        after_expiry, _ = await request(client, app, "POST", path, headers=auth, json=payload)
                        self.assertEqual(after_expiry, {**expected, "source": "cached"})
                        fetch.assert_awaited_once()
                    with patch.object(app.models, "provider_request", return_value={"data": []}) as fetch:
                        refresh, _ = await request(client, app, "POST", path, headers=auth, json={**payload, "refresh": True})
                        self.assertEqual(refresh, {"models": ["openrouter/free"], "source": "live"})
                        fetch.assert_awaited_once()

    async def test_backup_restores_into_another_workspace_and_keeps_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            async with serve(root / "original", 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                notebook, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            json={"name": "Bản sao"}, headers=auth)
                notebook_id = notebook["id"]
                added, _ = await request(client, app, "POST", f"/notebooks/{notebook_id}/sources", expected=202,
                                         headers=auth, json={
                    "title": "Nguồn", "kind": "text", "text": "Văn bản 😀", "topicIds": [],
                })
                source_item = added["source"]
                indexed, _ = await request(client, app, "GET", f"/notebooks/{notebook_id}/search?q=van+ban",
                                           headers=auth)
                self.assertEqual(indexed["items"][0]["id"], source_item["id"])
                job, _ = await request(client, app, "POST", "/backups", expected=202, headers=auth,
                                       json={"includeRawSources": True})
                result, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                artifact = result["artifact"]
                archive, _ = await request(client, app, "GET", f"/artifacts/{artifact['id']}/content", headers=auth)
                self.assertEqual(hashlib.sha256(archive).hexdigest(), artifact["sha256"])
            archive_path = Path(directory) / "backup.zip"
            archive_path.write_bytes(archive)
            with zipfile.ZipFile(archive_path) as backup:
                self.assertIn("workspace.sqlite", backup.namelist())
                self.assertEqual(json.loads(backup.read("manifest.json"))["sourceCount"], 1)
            destination = root / "restored"
            async with serve(destination, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                original, _ = await request(client, app, "POST", "/notebooks", expected=201,
                                            headers=auth, json={"name": "Before restore"})
                await request(client, app, "GET", f"/notebooks/{original['id']}/search?q=van+ban", headers=auth)
                bad, _ = await request(client, app, "POST", "/restores/upload", expected=201, headers=auth, data=b"bad")
                await request(client, app, "POST", "/restores/validate", expected=422, headers=auth,
                              json={"uploadArtifactId": bad["id"]})
                upload, _ = await request(client, app, "POST", "/restores/upload", expected=201,
                                          headers=auth, data=archive)
                job, _ = await request(client, app, "POST", "/restores/validate", expected=202,
                                       headers=auth, json={"uploadArtifactId": upload["id"]})
                summary, _ = await request(client, app, "GET", f"/jobs/{job['id']}/result", headers=auth)
                confirmation = {"validationJobId": job["id"], "manifestHash": summary["manifestHash"],
                                "confirmationToken": summary["confirmationToken"]}
                await request(client, app, "POST", "/restores/apply", expected=409, headers=auth,
                              json={**confirmation, "confirmationToken": "x" * 43})
                await request(client, app, "GET", f"/notebooks/{original['id']}", headers=auth)
                result, _ = await request(client, app, "POST", "/restores/apply", expected=202,
                                          headers=auth, json=confirmation)
                self.assertEqual(result["state"], "succeeded")
                restored, _ = await request(client, app, "GET", f"/notebooks/{notebook_id}", headers=auth)
                self.assertEqual(restored["name"], notebook["name"])
                revision_path = (f"/notebooks/{notebook_id}/sources/{source_item['id']}"
                                 f"/revisions/{source_item['activeRevisionId']}/content")
                restored_bytes, _ = await request(client, app, "GET", revision_path, headers=auth)
                self.assertEqual(restored_bytes, "Văn bản 😀".encode())
                indexed, _ = await request(client, app, "GET", f"/notebooks/{notebook_id}/search?q=van+ban",
                                           headers=auth)
                self.assertEqual(indexed["items"][0]["id"], source_item["id"])
                self.assertFalse(app.models.settings()["autoAnalyze"])
                self.assertIsNone(app.models.config()["api_key"])
            async with serve(destination, 0) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                reopened, _ = await request(client, app, "GET", f"/notebooks/{notebook_id}", headers=auth)
                self.assertEqual(reopened, restored)
            with closing(sqlite3.connect(destination / "workspace.sqlite")) as saved:
                self.assertEqual(saved.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(saved.execute("PRAGMA foreign_key_check").fetchall(), [])
            rollback, = root.glob("restored.rollback-*")
            with closing(sqlite3.connect(rollback / "workspace.sqlite")) as saved:
                self.assertEqual(saved.execute("SELECT name FROM notebooks").fetchone()[0], "Before restore")

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_model_vault_round_trips_windows_dpapi_bytes(self):
        sample = "fixture-đăng-ký"
        sealed = seal(sample)
        self.assertNotIn(sample, sealed)
        self.assertEqual(unseal(sealed), sample)
        ps = ("Add-Type -AssemblyName System.Security; "
              "$bytes = [Convert]::FromBase64String([Console]::In.ReadToEnd()); "
              "$raw = [Security.Cryptography.ProtectedData]::Unprotect($bytes, $null, 'CurrentUser'); "
              "[Console]::Write([Convert]::ToBase64String($raw))")
        returned = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            input=sealed, encoding="utf-8", timeout=15,
        )
        self.assertEqual(base64.b64decode(returned).decode("utf-8"), sample)
