"""Measure structure recovery and candidate extraction on labeled fixtures."""

import argparse
import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from itertools import combinations
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from types import SimpleNamespace

from aiohttp import ClientSession
from jsonschema import Draft202012Validator, ValidationError

from apps.local import structure_recovery, study_extraction
from apps.local.contracts import AppError, CONTRACTS, ROOT, compact, read_contract, unique_keys
from apps.local.model_settings import ModelSettings, checked_endpoint, classifier_url
from apps.local.parse_pdf import parse
from apps.local.sources import chunks


GOLD = ROOT / "tests/fixtures/structure-gold.json"
OLLAMA = "http://127.0.0.1:11434"
JEV_ENDPOINT = "https://openrouter.ai/api/v1/systemone"
LIVE_TEXT_HASHES = {
    "chat-vi": "d16cb4b7a75fd29a8373b4e5faee180b0c05a5231886d2fa7a3a8d72443620f0",
    "prose-vi": "f8f2ac5d29a52dd7609e7dc09deec7406a4340b50894fb791bb2c533c3ba418d",
    "chat-en": "0f31f51649e5e2994ed0d8348c2a0ffabc68680becc15bd3626112aa40870df4",
}


class MeasuredModels(ModelSettings):
    def __init__(self, meta=None, seed=None):
        super().__init__(SimpleNamespace(store=SimpleNamespace(meta=(meta or {}).get)))
        self.calls = []
        self.seed = seed

    async def provider_request(self, url, headers, body=None, **kwargs):
        started = perf_counter()
        is_chat = url == f"{OLLAMA}/v1/chat/completions"
        call = {"model": body.get("model"), "operation": "chat" if is_chat else "systemone"}
        if is_chat:
            body = {**body, "seed": self.seed, "temperature": 0}
        try:
            response = await super().provider_request(url, headers, body, **kwargs)
            envelope = response.get("result", response)
            if isinstance(envelope, dict):
                call["returnedModel"] = envelope.get("model")
                usage = envelope.get("usage")
                if isinstance(usage, dict):
                    call["usage"] = {key: usage[key] for key in (
                        "input_tokens", "output_tokens", "prompt_tokens", "completion_tokens", "cost")
                        if isinstance(usage.get(key), (int, float))}
            return response
        except AppError as error:
            call["error"] = error.code
            raise
        finally:
            call["ms"] = round((perf_counter() - started) * 1000, 1)
            self.calls.append(call)


def workspace(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT jev_key,use_jev FROM model_connection WHERE id=1").fetchone()
        meta = dict(db.execute("SELECT key,value FROM app_meta WHERE key='classifier_connection'"))
    if not row or not row[0] or not row[1]:
        raise ValueError("The selected workspace needs an enabled classifier connection.")
    models = MeasuredModels(meta)
    if classifier_url(models.classifier()) != JEV_ENDPOINT:
        raise ValueError("This benchmark's live scope is the saved OpenRouter System One endpoint.")
    return models, {"jev_key": row[0]}


def live_samples(gold):
    samples = [item for item in gold if item["id"] in LIVE_TEXT_HASHES]
    if (len(samples) != len(LIVE_TEXT_HASHES) or {item["id"] for item in samples} != LIVE_TEXT_HASHES.keys()
            or sum(len(item["outline"]) for item in samples) != 8
            or any(item["kind"] != "text" or "file" in item or
                   hashlib.sha256(item["text"].encode()).hexdigest() != LIVE_TEXT_HASHES[item["id"]]
                   for item in samples)):
        raise ValueError("Live scope must contain the original three text fixtures and eight boundaries.")
    return samples


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def scores(matched, predicted, expected):
    return {"matched": matched, "predicted": predicted, "expected": expected,
            "precision": ratio(matched, predicted), "recall": ratio(matched, expected),
            "f1": ratio(2 * matched, predicted + expected)}


def stability(sets):
    comparisons = list(combinations(sets, 2))
    return {
        "pairs": len(comparisons),
        "exactAgreement": ratio(sum(first == second for first, second in comparisons), len(comparisons)),
        "meanJaccard": mean(len(a & b) / len(a | b) if a or b else 1 for a, b in comparisons) if comparisons else None,
    }


def evaluate(source, result, expected, text_chunks, anchors):
    def position(cue):
        marker = anchors.get(cue, cue)
        return source.index(marker) + marker.index(cue)

    gold = {position(cue): position(parent) if parent is not None else None for cue, parent in expected}
    by_id = {entry["id"]: entry["start"] for entry in result["entries"]}
    by_chunk = {chunk["id"]: chunk for chunk in text_chunks}
    predicted, exact = {}, 0
    for entry in result["entries"]:
        start, end = entry["start"], entry["end"]
        predicted[start] = by_id.get(entry["parentId"])
        chunk = by_chunk[entry["chunkId"]]
        local = start - chunk["source_start"]
        exact += bool(source[start:end]) and 0 <= local and chunk["text"][local:local + end - start] == source[start:end]
    matched = gold.keys() & predicted.keys()
    confirmed = {entry["start"] for entry in result["entries"] if not entry["needsReview"]}
    correct_parents = {start for start in matched if predicted[start] == gold[start]}
    return {
        **scores(len(matched), len(predicted), len(gold)),
        "correctParents": len(correct_parents), "confirmedCorrectParents": len(correct_parents & confirmed),
        "parentAccuracy": ratio(len(correct_parents), len(matched)),
        "exactAnchors": exact, "needsReview": len(predicted) - len(confirmed),
        "warnings": result["errors"], "boundaries": [[start, parent] for start, parent in sorted(predicted.items())],
        "missed": [source[start:].splitlines()[0][:120] for start in sorted(gold.keys() - predicted.keys())],
        "extra": [source[start:].splitlines()[0][:120] for start in sorted(predicted.keys() - gold.keys())],
    }


def summarize_outline(cases, ids, method):
    selected = [case for case in cases if case["case"] in ids and case["method"] == method]
    if not selected:
        return None
    runs = []
    for index in sorted({case["run"] for case in selected}):
        group = [case for case in selected if case["run"] == index]
        totals = {key: sum(case[key] for case in group) for key in (
            "expected", "predicted", "matched", "correctParents", "confirmedCorrectParents", "exactAnchors", "needsReview")}
        runs.append({"run": index, **totals, **scores(totals["matched"], totals["predicted"], totals["expected"]),
                     "parentAccuracy": ratio(totals["correctParents"], totals["matched"]),
                     "confirmedParentCoverage": ratio(totals["confirmedCorrectParents"], totals["expected"]),
                     "warnings": sorted({warning for case in group for warning in case["warnings"]})})
    complete = [run["run"] for run in runs if not run["warnings"]]
    output = {}
    for name, with_parent in (("boundaryStability", False), ("parentStability", True)):
        output[name] = stability([
            {(case["case"], *(pair if with_parent else pair[:1]))
             for case in selected if case["run"] == index for pair in case["boundaries"]}
            for index in complete
        ])
    if method == "jev":
        output["medianWallMs"] = median(case["wallMs"] for case in selected)
    return {"runs": runs, "completedRuns": len(complete), **output}


async def compare(gold, approved, ask, models, repeats):
    cases = []
    for sample in gold:
        started = perf_counter()
        text = sample["text"] if "text" in sample else parse(ROOT / "tests/fixtures" / sample["file"])["text"]
        headings, tables = study_extraction.structure(text)
        text_chunks = [{"id": f"k{i}", "source_start": start, "text": piece}
                       for i, (start, _, piece) in enumerate(chunks(text, structured=sample["kind"] != "text"))]
        preprocess_ms = round((perf_counter() - started) * 1000, 1)
        methods = [("source", None, 1)]
        if ask and sample["id"] in approved:
            methods.append(("jev", ask, repeats))
        for name, classifier, count in methods:
            for run in range(1, count + 1):
                first = len(models.calls)
                started = perf_counter()
                result = await structure_recovery.recover(text, headings, tables, classifier)
                structure_recovery.attach_chunks(result, text_chunks)
                cases.append({
                    "case": sample["id"], "language": sample["lang"], "method": name, "run": run,
                    **evaluate(text, result, sample["outline"], text_chunks, sample.get("anchors", {})),
                    "tables": len(tables), "preprocessMs": preprocess_ms,
                    "wallMs": round((perf_counter() - started) * 1000, 1), "requests": len(models.calls) - first,
                })
    return cases


def term_names(sample, items):
    aliases = {study_extraction.key(alias): study_extraction.key(term)
               for term, names in sample.get("termAliases", {}).items() for alias in names}
    return {aliases.get(key, key) for name in items if (key := study_extraction.key(name))}


async def generate_candidates(models, model, text, schema, prompt):
    raw = await models.compatible_chat(
        {"model": model, "preset": "ollama", "timeout_seconds": 120, "cold_start_timeout_seconds": 180},
        checked_endpoint(f"{OLLAMA}/v1", False), None, prompt, compact({"source": text}), schema,
    )
    proposals = json.loads(raw, object_pairs_hook=unique_keys)
    Draft202012Validator(schema).validate(proposals)
    return proposals["candidates"]


async def compare_candidates(gold, language_model, model, classifier_models, ask, prior, repeats):
    cases = []
    schema = read_contract("study-candidates.schema.json")
    prompt = (CONTRACTS / "prompts" / "study-candidates.txt").read_text(encoding="utf-8")
    prompt += "\n\nJSON Schema:\n" + compact(schema)
    for sample in gold:
        if "terms" not in sample:
            continue
        text = sample["text"]
        chunk = {"text": text, "source_start": 0}
        expected = term_names(sample, sample["terms"])
        code = structure_recovery.source_candidates(chunk)
        for run in range(1, repeats + 1):
            first = len(language_model.calls)
            result = {"case": sample["id"], "run": run, "language": sample["lang"],
                      "gold": sorted(expected), "methods": {}}
            if prior is not None:
                previous = prior.get((sample["id"], run), {})
                generated = previous.get("proposals")
                if generated is not None:
                    Draft202012Validator(schema).validate({"candidates": generated})
                else:
                    result["llmError"] = previous.get("llmError", "MISSING_RUN")
            elif model is not None:
                try:
                    generated = await generate_candidates(language_model, model, text, schema, prompt)
                except (AppError, ValueError, ValidationError) as error:
                    result["llmError"] = getattr(error, "code", "MODEL_OUTPUT_INVALID")
                    generated = None
            else:
                generated = None
            result["llmCalls"] = language_model.calls[first:]
            proposals = {"code": code}
            if generated is not None:
                result["proposals"] = generated
                proposals["llm"] = generated
                proposals["combined"] = code + generated[:12 - len(code)]
            for name, items in proposals.items():
                anchored = [item for item in items if structure_recovery.candidate_anchor(
                    text, chunk, item["name"].strip(), item["quote"])]
                names = term_names(sample, (item["name"] for item in anchored))
                result["methods"][name] = {"names": sorted(names), "raw": len(items), "anchored": len(anchored),
                                            **scores(len(expected & names), len(names), len(expected))}
                if ask:
                    first = len(classifier_models.calls)
                    try:
                        nodes, warnings = await structure_recovery.select_candidates(text, chunk, anchored, ask)
                        chosen = term_names(sample, (node["name"] for node in nodes))
                        result["methods"][f"{name}+jev"] = {
                            "names": sorted(chosen), "warnings": sorted(warnings),
                            **scores(len(expected & chosen), len(chosen), len(expected)),
                        }
                    except AppError as error:
                        result["methods"][f"{name}+jev"] = {"error": error.code}
                    result["methods"][f"{name}+jev"]["calls"] = classifier_models.calls[first:]
            cases.append(result)
    return cases


def summarize_candidates(cases):
    output = {}
    for method in sorted({method for case in cases for method in case["methods"]}):
        by_run = []
        for run in sorted({case["run"] for case in cases}):
            rows = [case for case in cases if case["run"] == run]
            valid = [case["methods"][method] for case in rows if "names" in case["methods"].get(method, {})]
            expected = sum(len(case["gold"]) for case in rows)
            by_run.append({"run": run, "scoredCases": len(valid), "cases": len(rows),
                           **scores(sum(row["matched"] for row in valid), sum(row["predicted"] for row in valid), expected)})
        stable = [row["run"] for row in by_run if row["cases"] == row["scoredCases"] and all(
            "MODEL_OUTPUT_INVALID" not in case["methods"][method].get("warnings", ())
            for case in cases if case["run"] == row["run"])]
        output[method] = {"runs": by_run, "stability": stability([
            {(case["case"], name) for case in cases if case["run"] == run for name in case["methods"][method]["names"]}
            for run in stable
        ])}
    return output


async def ollama_info(model):
    async with ClientSession() as client:
        async with client.get(f"{OLLAMA}/api/tags", timeout=10) as reply:
            reply.raise_for_status()
            tags = (await reply.json())["models"]
        async with client.get(f"{OLLAMA}/api/version", timeout=10) as reply:
            reply.raise_for_status()
            version = (await reply.json())["version"]
    entry = next((entry for entry in tags if entry["name"] == model and not entry.get("remote_model")), None)
    if not entry:
        raise ValueError("Select an installed, local Ollama model by its full tag.")
    return {"model": model, "digest": entry["digest"], "ollamaVersion": version}


async def run(args):
    payload = GOLD.read_bytes()
    corpus_hash = hashlib.sha256(payload).hexdigest()
    gold = json.loads(payload)
    content_hash = hashlib.sha256(compact(gold).encode()).hexdigest()
    approved = {sample["id"] for sample in live_samples(gold)}
    classifier, row = workspace(args.workspace) if args.workspace else (MeasuredModels(), None)
    local = MeasuredModels(seed=args.seed)
    prior, settings = None, None
    if args.proposals:
        saved = json.loads(args.proposals.read_bytes())
        same_corpus = saved["corpusSha256"] == corpus_hash or saved.get("corpusContentSha256") == content_hash
        if not same_corpus or saved["repeats"] != args.repeats:
            raise ValueError("Use proposals from the same corpus and repeat count.")
        prior = {(item["case"], item["run"]): item for item in saved["candidates"]}
        settings = saved["ollama"]
    elif args.ollama:
        settings = {**await ollama_info(args.ollama), "seed": args.seed, "temperature": 0}

    async def ask(payload):
        return await classifier.classifier_answers(row, payload)

    report = {"corpusSha256": corpus_hash, "corpusContentSha256": content_hash, "structureVersion": structure_recovery.VERSION,
              "repeats": args.repeats, "ollama": settings}
    if args.phase != "candidates":
        cases = await compare(gold, approved, ask if row else None, classifier, args.repeats)
        report.update(cases=cases, outline={
            "sourceAll": summarize_outline(cases, {item["id"] for item in gold}, "source"),
            "sourceLiveSubset": summarize_outline(cases, approved, "source"),
            "jevLiveSubset": summarize_outline(cases, approved, "jev"),
        })
    if args.phase != "outline":
        samples = [sample for sample in gold if not row or sample["id"] in approved]
        terms = await compare_candidates(samples, local, args.ollama, classifier, ask if row else None, prior, args.repeats)
        report.update(candidates=terms, candidateSummary=summarize_candidates(terms))
    report["classifierCalls"] = classifier.calls
    if classifier.calls:
        report["medianClassifierMs"] = median(call["ms"] for call in classifier.calls)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Read the saved OpenRouter classifier from this SQLite file")
    parser.add_argument("--phase", choices=["all", "outline", "candidates"], default="all")
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--seed", type=int, default=42)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--ollama", help="Generate candidates with this installed local model")
    source.add_argument("--proposals", type=Path, help="Reuse candidates from a completed local benchmark")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = json.dumps(asyncio.run(run(args)), ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()
