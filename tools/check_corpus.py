"""Exercise local import and search against a supplied Chronoscribble corpus ZIP."""

import argparse
import asyncio
import json
import math
import sqlite3
import tempfile
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath
from time import perf_counter
from uuid import uuid4
from zipfile import ZipFile

from aiohttp import ClientSession, CookieJar

from apps.local.contracts import DEFAULTS
from apps.local.notebook_content import search_key
from apps.local.server import serve

MEDIA = {".md": "text/markdown", ".markdown": "text/markdown", ".pdf": "application/pdf", ".txt": "text/plain"}
SEARCH_CASES = (
    ("06_quang_hop_vi.txt", "quang hop"),
    ("06_quang_hop_vi.txt", "lục lạp"),
    ("13_tiny_note.txt", "Calvin cycle"),
    ("01_mqtt_intro_en.md", "home/+/temperature"),
    ("09_conflicting_facts_mqtt.md", "1884"),
    ("10_prompt_injection_test.md", "Known issues"),
)


async def run(archive, copies):
    with tempfile.TemporaryDirectory(prefix="chronoscribble-corpus-") as folder:
        async with serve(folder, 0) as app, ClientSession(
            base_url=app.origin, cookie_jar=CookieJar(unsafe=True), headers={"Origin": app.origin},
        ) as client:
            async def request(method, path, *, body=None, data=None, params=None, expected=None, binary=False):
                headers = {"Idempotency-Key": str(uuid4())} if method == "POST" else {}
                if data is not None:
                    headers["Content-Type"] = "application/octet-stream"
                async with client.request(method, "/api/v1" + path, headers=headers,
                                          json=body, data=data, params=params) as response:
                    result = await response.read() if binary else await response.json()
                    if expected is not None and response.status != expected:
                        raise ValueError(f"{method} {path}: expected {expected}, got {response.status}")
                    return response.status, result

            _, session = await request("POST", "/session/bootstrap", body={"token": app.bootstrap}, expected=200)
            client.headers["X-CSRF-Token"] = session["csrfToken"]
            _, notebook = await request("POST", "/notebooks", body={"name": "Corpus"}, expected=201)
            prefix = f"/notebooks/{notebook['id']}"
            imported, imports, unexpected_imports = {}, [], []
            names = sorted(info.filename for info in archive.infolist()
                           if not info.is_dir() and PurePosixPath(info.filename).parts[:-1] == ("docs",))
            if not names or len(names) != len(set(names)):
                raise ValueError("Expected distinct files directly inside docs/.")
            for entry in names:
                name = PurePosixPath(entry).name
                media = MEDIA.get(Path(name).suffix.lower(), "application/octet-stream")
                info = archive.getinfo(entry)
                if info.file_size > DEFAULTS["ingestion"]["maxUploadBytes"]:
                    imports.append({"file": name, "httpStatus": 413, "code": "PAYLOAD_TOO_LARGE"})
                    continue
                content = archive.read(info)
                start = perf_counter()
                status, result = await request("POST", prefix + "/uploads", body={
                    "fileName": name, "mediaType": media, "byteSize": len(content), "sha256": sha256(content).hexdigest(),
                })
                if status == 201:
                    path = prefix + f"/uploads/{result['id']}"
                    await request("PUT", path + "/content", data=content, expected=200)
                    status, result = await request("POST", path + "/finalize", body={})
                received = {"file": name, "httpStatus": status, "importMs": round((perf_counter() - start) * 1000, 2)}
                imports.append(received)
                expected = ((415, "UNSUPPORTED_MEDIA_TYPE") if media == "application/octet-stream" else
                            (422, "INVALID_DOCUMENT") if not content else (202, None))
                if (status, result.get("code")) != expected:
                    unexpected_imports.append(name)
                if status != 202:
                    received["code"] = result.get("code")
                    continue
                source = result["source"]
                revision = source["activeRevisionId"]
                _, original = await request("GET", f"{prefix}/sources/{source['id']}/revisions/{revision}/content",
                                            expected=200, binary=True)
                received["originalRoundTrip"] = original == content
                text = app.store.one("SELECT text FROM source_texts WHERE revision_id=?", revision)["text"]
                imported[name] = {"id": source["id"], "text": text}

            truth = json.loads(archive.read("eval/ground_truth.json"))
            cases, nonliteral = set(), []
            folded = {name: search_key(name + "\n" + row["text"]) for name, row in imported.items()}
            for name, terms in truth["expected_concepts"].items():
                if name not in imported:
                    continue
                for term in terms:
                    if search_key(term) in folded[name]:
                        cases.add((name, term))
                    else:
                        nonliteral.append({"file": name, "term": term})
            cases.update((name, term) for name, term in SEARCH_CASES if name in imported)

            async def search(path, term, kind="source"):
                start = perf_counter()
                _, result = await request("GET", path + "/search",
                                          params={"q": term, "entityType": kind, "limit": 200}, expected=200)
                return result, (perf_counter() - start) * 1000

            misses, parity_mismatches = [], []
            terms = sorted({term for _, term in cases})
            for term in [*terms, '"QoS"', "q", "no-match-4ef3"]:
                found, _ = await search(prefix, term)
                ids = {item["id"] for item in found["items"]}
                misses.extend({"file": name, "query": query} for name, query in sorted(cases)
                              if query == term and imported[name]["id"] not in ids)
                literal = search_key(term)
                expected = {name for name, text in folded.items() if literal in text}
                actual = {name for name, row in imported.items() if row["id"] in ids}
                if expected != actual or len(actual) != len(ids):
                    parity_mismatches.append({"query": term, "missing": sorted(expected - actual),
                                              "extra": sorted(actual - expected), "unknownIds": len(ids) - len(actual)})

            _, concept = await request("POST", prefix + "/concepts", body={
                "names": {"en": "Publish/Subscribe"}, "userNote": "", "contentStatus": "mentioned_only",
            }, expected=201)
            # The alpha can read accepted aliases but has no alias editor.
            with app.store.transaction():
                app.store.run("INSERT INTO concept_aliases VALUES (?,?,?,?,?,'user',1)",
                              str(uuid4()), notebook["id"], concept["id"], "Pub/Sub", "en")
                app.store.touch(notebook["id"], True)
            result, _ = await search(prefix, "Pub/Sub", "concept")
            alias_found = any(item["id"] == concept["id"] for item in result["items"])

            timings = {}
            sizes = {prefix: {"sources": len(imported), "characters": sum(len(row["text"]) for row in imported.values())}}
            if copies:
                with app.store.transaction():
                    scaled = app.store.create_notebook("Scaled corpus")
                    sizes[f"/notebooks/{scaled['id']}"] = {"sources": copies * len(imported), "characters": 0}
                    for index in range(copies):
                        for name, row in imported.items():
                            text = f"Corpus copy {index + 1}\n\n" + row["text"]
                            app.sources.create_text(None, {"notebookId": scaled["id"]}, {
                                "title": f"{name} [{index + 1}]", "kind": "text", "text": text, "topicIds": [],
                            })
                            sizes[f"/notebooks/{scaled['id']}"]["characters"] += len(text)
            sample = list(dict.fromkeys([*(term for _, term in SEARCH_CASES if term in terms),
                                         "QoS", "no-match-4ef3", "q"]))
            for path, size in sizes.items():
                _, first = await search(path, sample[0])
                long_queries, short_queries = [], []
                for _ in range(5):
                    for term in sample:
                        _, elapsed = await search(path, term)
                        (long_queries if len(search_key(term)) >= 3 else short_queries).append(elapsed)
                durations = sorted(long_queries + short_queries)
                timings["corpus" if path == prefix else "scaled"] = {
                    **size, "firstMs": round(first, 2), "samples": len(durations),
                    "p50Ms": round(durations[math.ceil(0.5 * len(durations)) - 1], 2),
                    "p95Ms": round(durations[math.ceil(0.95 * len(durations)) - 1], 2),
                    "longQueryP95Ms": round(sorted(long_queries)[math.ceil(0.95 * len(long_queries)) - 1], 2),
                    "shortQueryP95Ms": round(max(short_queries), 2),
                }
            return {
                "sqliteVersion": sqlite3.sqlite_version, "imports": imports,
                "unexpectedImports": unexpected_imports,
                "searchCases": len(cases), "searchMisses": misses, "nonliteralGoldTerms": nonliteral,
                "searchParityMismatches": parity_mismatches,
                "acceptedAliasFound": alias_found, "timings": timings,
                "extractionJobs": app.store.one("SELECT COUNT(*) FROM jobs WHERE kind='extract'")[0],
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--copies", type=int, default=0, help="Repeat the imported text in a second notebook for timing.")
    args = parser.parse_args()
    if args.copies < 0:
        parser.error("--copies must be nonnegative.")
    with args.archive.open("rb") as source:
        digest = file_digest(source, "sha256").hexdigest()
        with ZipFile(source) as archive:
            report = asyncio.run(run(archive, args.copies))
    report["archiveSha256"] = digest
    print(json.dumps(report, indent=2, ensure_ascii=True))
    return int(bool(report["searchMisses"] or report["searchParityMismatches"] or report["unexpectedImports"]) or
               not report["acceptedAliasFound"] or report["extractionJobs"] > 0 or
               any(row.get("originalRoundTrip") is False or row["httpStatus"] >= 500 for row in report["imports"]))


if __name__ == "__main__":
    raise SystemExit(main())
