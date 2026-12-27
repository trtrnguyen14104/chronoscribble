"""Compare the current extraction worker with and without Jev topic hints."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import re
import tempfile
from collections import Counter
from time import perf_counter
from uuid import uuid4

from aiohttp import ClientSession, CookieJar

from apps.local.contracts import AppError, ROOT
from apps.local.model_settings import CLASSIFIERS, PRESETS
from apps.local.notebook_content import identity_key
from apps.local.server import serve

GOLD = ROOT / "tests/fixtures/jev-gold.json"
ARMS = ("off", "suggestion", "hint")


def jev_connection(live):
    if live:
        model = os.environ.get("CHRONOSCRIBBLE_BENCH_JEV_MODEL", "").strip()
        key = os.environ.get("CHRONOSCRIBBLE_BENCH_JEV_KEY", "").strip()
        if not model or not key:
            raise ValueError("Set CHRONOSCRIBBLE_BENCH_JEV_MODEL and CHRONOSCRIBBLE_BENCH_JEV_KEY before using --live.")
        if not re.fullmatch(r"jev-\d+\.\d+\.\d+", model):
            raise ValueError("Use a versioned TypeSafe model ID for CHRONOSCRIBBLE_BENCH_JEV_MODEL.")
        base = CLASSIFIERS["typesafe"].removesuffix("/v1/systemone")
    else:
        model, key, base = "fixture-jev", "benchmark-fixture", "http://127.0.0.1:1"
    return {"classifierConnection": {"preset": "custom", "model": model, "baseUrl": base}, "jevKey": key}


def profile(live):
    classifier = jev_connection(live)
    if live:
        primary_url = os.environ.get("CHRONOSCRIBBLE_BENCH_PRIMARY_URL", "").strip()
        primary_model = os.environ.get("CHRONOSCRIBBLE_BENCH_PRIMARY_MODEL", "").strip()
        if not primary_url or not primary_model:
            raise ValueError("Set CHRONOSCRIBBLE_BENCH_PRIMARY_URL and CHRONOSCRIBBLE_BENCH_PRIMARY_MODEL before using --live.")
        primary_preset = os.environ.get("CHRONOSCRIBBLE_BENCH_PRIMARY_PRESET", "custom")
        if primary_preset not in PRESETS:
            raise ValueError("Set CHRONOSCRIBBLE_BENCH_PRIMARY_PRESET to an existing compatible preset.")
        primary_key = os.environ.get("CHRONOSCRIBBLE_BENCH_PRIMARY_KEY")
    else:
        primary_url, primary_model = "http://127.0.0.1:1/v1", "fixture-chat"
        primary_preset = "custom"
        primary_key = None
    primary = {
        "provider": "openai_compatible", "preset": primary_preset, "baseUrl": primary_url,
        "model": primary_model, "allowInsecure": False,
        **({"apiKey": primary_key} if primary_key else {}),
    }
    return primary, classifier


def set_counts(predicted, expected):
    return {"matched": len(predicted & expected), "predicted": len(predicted), "expected": len(expected)}


def relation_key(source, kind, target):
    if kind == "alternative":
        source, target = sorted((source, target))
    return source, kind, target


def probability(value):
    return type(value) in (float, int) and 0 <= value <= 1


def reported_usage(response):
    usage = response.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    cost = usage.get("cost")
    result = {"reportedCost": cost if type(cost) in (float, int) and 0 <= cost < math.inf else None}
    for name, fields in (("inputTokens", ("input_tokens", "prompt_tokens")),
                         ("outputTokens", ("output_tokens", "completion_tokens"))):
        count = next((usage[field] for field in fields if field in usage), None)
        result[name] = count if type(count) is int and count >= 0 else None
    return result


def score(case, draft):
    aliases = {identity_key(name): names[0] for names in case["concepts"] for name in names}
    expected_concepts = {names[0] for names in case["concepts"]}
    expected_relations = {relation_key(*relation[:3]) for relation in case["relations"]}
    concepts, relations = set(), set()
    blocked = 0
    for part in draft["chunks"]:
        labels = {}
        output = part.get("output", {})
        blocked += len(output.get("errors", []))
        for item in output.get("nodes", []):
            normalized = identity_key(item["name"])
            label = aliases.get(normalized, "Unmatched: " + normalized)
            labels[item["localId"]] = label
            concepts.add(label)
        for item in output.get("relations", []):
            names = []
            for field in ("fromLocalId", "toLocalId"):
                reference = item[field]
                if isinstance(reference, list):
                    matches = {labels.get(identifier) for identifier in reference}
                    names.append(next(iter(matches)) if len(matches) == 1 else None)
                else:
                    names.append(labels.get(reference, aliases.get(identity_key(reference))))
            if all(names):
                relations.add(relation_key(names[0], item["type"], names[1]))
    return {
        "concepts": set_counts(concepts, expected_concepts),
        "relations": set_counts(relations, expected_relations),
        "reversedRelations": len((relations - expected_relations) & {
            (target, kind, source) for source, kind, target in expected_relations if kind != "alternative"
        }),
        "blockedItems": blocked,
    }


def simulated_reply(body, case):
    usage = {"input_tokens": 100, "output_tokens": 10}
    if questions := body.get("questions"):
        if "check" in questions:
            return {"answers": {"check": {"type": "noul", "noul": 1}}}
        if case["id"] == "negation-en":
            raise AppError(503, "MODEL_PROVIDER_BUSY", "Simulated classifier overload.")
        choice = next((key for key, name in questions["topic"]["criteria"].items() if name == case["topic"]), "none")
        return {"model": body["model"], "usage": usage, "answers": {"topic": {"type": "choice", "choice": choice}}}

    properties = body.get("response_format", {}).get("json_schema", {}).get("schema", {}).get("properties", {})
    if "marker" in properties:
        value = {"marker": properties["marker"]["enum"][0]}
    else:
        envelope = json.loads(body["messages"][1]["content"])
        if envelope["task"] == "classify_topic":
            value = {"choice": next(key for key, name in envelope["topics"].items() if name == case["topic"])}
        elif case["id"] == "mixed-vi" and envelope["task"] == "extract":
            value = "Simulated non-object output to exercise repair."
        else:
            ids = {names[0]: f"concept_{i}" for i, names in enumerate(case["concepts"])}
            value = {
                "lang": case["lang"], "warnings": [],
                "nodes": [{
                    "localId": local_id, "name": name, "kind": "concept", "definition": "", "md": "",
                    "quotes": [case["text"]], "blockId": None,
                } for name, local_id in ids.items() if name in envelope["chunk"]["text"]],
                "relations": [{
                    "fromLocalId": ids[source], "toLocalId": ids[target],
                    "type": "related" if kind in ("includes", "other") else kind, "note": "",
                } for source, kind, target, _ in case["relations"]
                 if source in envelope["chunk"]["text"] and target in envelope["chunk"]["text"]],
            }
    return {"model": body["model"], "usage": usage, "choices": [{
        "finish_reason": "stop", "message": {"content": json.dumps(value, ensure_ascii=False)},
    }]}


def call_stats(records):
    result = {}
    for operation in ("jev", "fallback", "extract", "repair"):
        calls = [item for item in records if item["operation"] == operation]
        if not calls:
            continue
        totals = {}
        for metric in ("inputTokens", "outputTokens", "reportedCost"):
            values = [item[metric] for item in calls if item[metric] is not None]
            totals[metric] = sum(values) if values else None
            totals[metric + "Unreported"] = len(calls) - len(values)
        result[operation] = {"requests": len(calls), **totals}
    return result


def summarize(rows):
    summary = {}
    for arm in ARMS:
        runs = [row for row in rows if row["arm"] == arm]
        original = [row for row in runs if row["order"] == "original"]
        reversed_runs = [row for row in runs if row["order"] == "reversed"]
        scored = {}
        for field in ("concepts", "relations"):
            counts = Counter()
            for row in original:
                counts.update(row["score"][field])
            scored[field] = {
                **counts,
                "precision": counts["matched"] / counts["predicted"] if counts["predicted"] else None,
                "recall": counts["matched"] / counts["expected"] if counts["expected"] else None,
            }
        original_jev = {row["case"]: row["suggestedTopic"] for row in original if row["directJev"]}
        order_pairs = [row for row in reversed_runs if row["directJev"] and row["case"] in original_jev]
        durations = sorted(row["elapsedMs"] for row in original)
        summary[arm] = {
            **scored,
            "runs": len(runs),
            "failed": sum(row["state"] != "succeeded" for row in runs),
            "incomplete": sum(not row["complete"] for row in original),
            "fallbacks": sum(row["fallback"] for row in runs),
            "topicTrials": len(original) if arm != "off" else None,
            "topicCorrect": sum(row["topicCorrect"] is True for row in original) if arm != "off" else None,
            "topicUnresolved": sum(not row["topicResolved"] for row in original) if arm != "off" else None,
            "directJevRuns": len(original_jev),
            "directJevCorrect": sum(row["directJev"] and row["topicCorrect"] is True for row in original),
            "noTopicCases": sum(row["expectedTopic"] is None for row in original) if arm != "off" else None,
            "falseTopicSuggestions": sum(row["expectedTopic"] is None and row["suggestedTopic"] is not None
                                         for row in original) if arm != "off" else None,
            "optionOrderPairs": len(order_pairs),
            "optionOrderChanges": sum(row["suggestedTopic"] != original_jev[row["case"]] for row in order_pairs),
            "reversedRelations": sum(row["score"]["reversedRelations"] for row in original),
            "blockedItems": sum(row["score"]["blockedItems"] for row in original),
            "p95Ms": durations[math.ceil(0.95 * len(durations)) - 1],
            "calls": call_stats([call for row in original for call in row["calls"]]),
            "orderCheckCalls": call_stats([call for row in reversed_runs for call in row["calls"]]),
        }
    return summary


def hint_pairs(rows):
    suggestions = {(row["case"], row["order"]): row for row in rows if row["arm"] == "suggestion"}
    pairs = [(suggestions[row["case"], row["order"]], row) for row in rows if row["arm"] == "hint"]
    return {
        "trials": len(pairs),
        "sameResolvedTopic": sum(left["topicResolved"] and right["topicResolved"] and
                                 left["suggestedTopic"] == right["suggestedTopic"] for left, right in pairs),
        "hintAppliedWithSameResolvedTopic": sum(
            left["topicResolved"] and left["suggestedTopic"] is not None and
            left["suggestedTopic"] == right["suggestedTopic"] and
            any(call.get("topicHint") == right["suggestedTopic"] for call in right["calls"])
            for left, right in pairs
        ),
    }


async def run(cases, *, live=False):
    primary, classifier = profile(live)
    rows = []
    focused = None
    calls = []
    with tempfile.TemporaryDirectory(prefix="chronoscribble-jev-bench-") as folder:
        async with serve(folder, 0) as app, ClientSession(
            base_url=app.origin, cookie_jar=CookieJar(unsafe=True), headers={"Origin": app.origin},
        ) as client:
            transport = app.models.provider_request
            infer = app.extraction.infer_study

            async def request(method, path, body=None, revision=None, expected=200):
                headers = {"Idempotency-Key": str(uuid4())} if method == "POST" else {}
                if revision is not None:
                    headers["If-Match"] = f'"{revision}"'
                async with client.request(method, "/api/v1" + path, json=body, headers=headers) as response:
                    result = await response.json()
                    if response.status != expected:
                        raise ValueError(f"{method} {path}: {response.status} {result.get('code', 'UNKNOWN')}")
                    return result

            async def observe(url, headers, body=None, **options):
                operation = None
                envelope = None
                result = {}
                start = perf_counter()
                if focused:
                    if "questions" in body:
                        operation = "jev"
                        question = body["questions"]["topic"]
                        if focused["order"] == "reversed":
                            body = {**body, "questions": {"topic": {
                                **question, "criteria": dict(reversed(list(question["criteria"].items()))),
                            }}}
                    else:
                        envelope = json.loads(body["messages"][1]["content"])
                        operation = envelope["task"]
                        if operation == "classify_topic":
                            operation = "fallback"
                        elif operation == "supplement":
                            operation = "repair"
                error = None
                try:
                    result = await transport(url, headers, body, **options) if live else simulated_reply(
                        body, focused["case"] if focused else None,
                    )
                    return result
                except AppError as exc:
                    error = exc.code
                    raise
                finally:
                    if operation:
                        response = result if isinstance(result, dict) else {}
                        model = response.get("model")
                        record = {
                            "operation": operation, "requestedModel": body["model"],
                            "model": model if isinstance(model, str) else None,
                            "elapsedMs": round((perf_counter() - start) * 1000, 2), "error": error,
                            **reported_usage(response),
                        }
                        if operation == "jev":
                            record["options"] = list(body["questions"]["topic"]["criteria"])
                            answers = response.get("answers")
                            answer = answers.get("topic") if isinstance(answers, dict) else None
                            if isinstance(answer, dict):
                                criteria = body["questions"]["topic"]["criteria"]
                                choice = answer.get("choice")
                                record["answer"] = {"choice": choice} if isinstance(choice, str) and choice in criteria else {}
                                if probability(answer.get("confidence")):
                                    record["answer"]["confidence"] = answer["confidence"]
                                distribution = answer.get("probabilities")
                                if isinstance(distribution, dict):
                                    record["answer"]["probabilities"] = {
                                        key: value for key, value in distribution.items() if key in criteria and probability(value)
                                    }
                        elif operation == "fallback":
                            try:
                                answer = json.loads(response["choices"][0]["message"]["content"])
                                choice = answer["choice"]
                                if isinstance(choice, str) and choice in envelope["topics"]:
                                    record["answer"] = {"choice": choice}
                            except (KeyError, IndexError, TypeError, ValueError, RecursionError):
                                pass
                        else:
                            record["topicHint"] = envelope.get("topicHint")
                        calls.append(record)

            async def infer_trial(job, data, text, chunk, units, sections, previous, progress, total, hint, known_names, plan):
                if focused["arm"] != "hint":
                    hint = None
                return await infer(job, data, text, chunk, units, sections, previous, progress, total, hint, known_names, plan)

            app.models.provider_request = observe
            app.extraction.infer_study = infer_trial
            # This experiment compares topic hints on the historical extraction protocol.
            app.extraction.semantic_engine = lambda _connection, _options: None
            session = await request("POST", "/session/bootstrap", {"token": app.bootstrap})
            client.headers["X-CSRF-Token"] = session["csrfToken"]
            imported = {}
            for case in cases:
                notebook = await request("POST", "/notebooks", {"name": case["id"]}, expected=201)
                prefix = f"/notebooks/{notebook['id']}"
                for topic in case["topics"]:
                    await request("POST", f"{prefix}/topics", {
                        "name": topic, "sourceIds": [], "conceptIds": [],
                    }, expected=201)
                result = await request("POST", f"{prefix}/sources", {
                    "title": case["title"], "kind": "text", "text": case["text"], "topicIds": [],
                }, expected=202)
                imported[case["id"]] = result["source"]

            async def configure(use_jev):
                path = "/settings/model"
                old = await request("GET", path)
                settings = {**primary, **(classifier if use_jev else {}), "useJev": use_jev, "autoAnalyze": False}
                saved = await request("PATCH", path, settings, old["revision"])
                probe = await request("POST", f"{path}/test")
                if use_jev and probe.get("classifierError"):
                    raise ValueError("Jev probe failed: " + probe["classifierError"])
                grant = {key: value for key, value in settings.items() if key not in ("apiKey", "jevKey")}
                await request("PATCH", path, {**grant, "autoAnalyze": True}, saved["revision"])
                return probe

            async def trial(case, arm, order):
                nonlocal focused
                source = imported[case["id"]]
                calls.clear()
                focused = {"case": case, "arm": arm, "order": order}
                start = perf_counter()
                with app.store.transaction():
                    job_id = app.extraction.queue(
                        source["notebookId"], source, app.extraction.connection(),
                        {"outputLang": case["lang"]}, reset=True,
                    )["id"]
                async with asyncio.timeout(900):
                    while (job := app.sources.job(job_id))["state"] in ("queued", "running", "cancel_requested"):
                        await asyncio.sleep(0.01)
                elapsed_ms = round((perf_counter() - start) * 1000, 2)
                saved = app.store.one("SELECT result_json FROM jobs WHERE id=?", job_id)
                draft = json.loads(saved[0]) if saved and saved[0] else {"complete": False}
                draft["chunks"] = [
                    {"chunkId": row["id"], **json.loads(row["result_json"])} for row in app.store.all("""
                        SELECT k.id,sc.result_json FROM study_chunks sc JOIN chunks k ON k.id=sc.chunk_id
                        WHERE k.source_revision_id=? ORDER BY k.chunk_index
                    """, source["activeRevisionId"])
                ]
                suggested = draft.get("topicSuggestion", {}).get("name")
                classifier_call = next((call for call in reversed(calls) if call["operation"] in ("jev", "fallback")), {})
                choice = classifier_call.get("answer", {}).get("choice")
                resolved = suggested is not None or choice == "none"
                rows.append({
                    "case": case["id"], "language": case["lang"], "arm": arm, "order": order,
                    "sourceRevisionId": source["activeRevisionId"],
                    "state": job["state"], "error": job.get("error", {}).get("code"), "complete": draft["complete"],
                    "expectedTopic": case["topic"], "suggestedTopic": suggested,
                    "topicResolved": resolved,
                    "topicCorrect": resolved and suggested == case["topic"] if arm != "off" else None,
                    "fallback": draft.get("classifierFallback", False), "directJev": draft.get("classifier") == "jev",
                    "score": score(case, draft), "calls": list(calls),
                    "draftChunks": draft["chunks"],
                    "elapsedMs": elapsed_ms,
                })
                focused = None

            probes = {"off": await configure(False)}
            for case in cases:
                await trial(case, "off", "original")
            probes["jev"] = await configure(True)
            for index, case in enumerate(cases):
                pairs = [(arm, order) for arm in ARMS[1:] for order in ("original", "reversed")]
                for arm, order in pairs if index % 2 == 0 else reversed(pairs):
                    await trial(case, arm, order)
            return {
                "mode": "live-synthetic-corpus" if live else "simulated",
                "environment": {"python": platform.python_version(), "platform": platform.platform()},
                "profile": {"primaryModel": primary["model"], "primaryPreset": primary["preset"],
                            "classifierModel": classifier["classifierConnection"]["model"],
                            "outputTokens": app.models.output_tokens()},
                "promptHash": hashlib.sha256(app.extraction.study_instructions.encode()).hexdigest(),
                "schemaHash": hashlib.sha256((ROOT / "packages/contracts/study-extraction.schema.json").read_bytes()).hexdigest(),
                "probes": {arm: {key: result[key] for key in ("schemaSupport", "classifier") if key in result}
                           for arm, result in probes.items()},
                "samePrimarySchemaSupport": probes["off"].get("schemaSupport") == probes["jev"].get("schemaSupport"),
                "summary": summarize(rows),
                "byLanguage": {language: summarize([row for row in rows if row["language"] == language])
                               for language in sorted({row["language"] for row in rows})},
                "hintPairs": hint_pairs(rows),
                "runs": rows,
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send only the bundled synthetic corpus to configured providers.")
    args = parser.parse_args()
    raw = GOLD.read_bytes()
    try:
        report = asyncio.run(run(json.loads(raw), live=args.live))
    except (ValueError, TimeoutError) as error:
        parser.exit(1, f"Benchmark failed: {error or 'job timeout'}\n")
    report["corpusHash"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False))
    return int(any(row["state"] != "succeeded" for row in report["runs"]))


if __name__ == "__main__":
    raise SystemExit(main())
