"""Measure table ownership, source anchors, reading order, and model extraction."""

import argparse
import asyncio
import json
import re
from bisect import bisect_right
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from aiohttp import ClientSession
from pypdf import PdfReader

from apps.local import structure_recovery, study_extraction
from apps.local.contracts import Api, AppError, CONTRACTS, ROOT, compact, read_contract, unique_keys
from apps.local.model_settings import checked_endpoint
from apps.local.parse_pdf import parse
from apps.local.sources import INGESTION, chunks, normalize_source, sha256
from tools.benchmark_structure import MeasuredModels, OLLAMA, scores, stability


GOLD = ROOT / "tests/fixtures/document-quality-gold.json"


def metric(expected, actual):
    correct = len(expected & actual)
    return {"correct": correct, **scores(correct, len(actual), len(expected))}


def order_score(region, pairs):
    return {"correct": sum(0 <= region.find(a) < region.find(b) for a, b in pairs), "expected": len(pairs),
            "missingAnchors": sorted({value for pair in pairs for value in pair if value not in region})}


def load(sample, cache):
    if "text" in sample:
        return normalize_source(sample["text"]), ()
    path = ROOT / "tests/fixtures" / sample["fixture"] if "fixture" in sample else cache / sample["file"]
    if sha256(path.read_bytes()) != sample["sha256"]:
        raise ValueError(f"Source digest changed for {sample['id']}")
    if sample["kind"] == "pdf":
        document = parse(path)
        return document["text"], document["locations"]
    return normalize_source(path.read_text(encoding="utf-8")), ()


def chunk_probe(text, tables, structured, sizes):
    blocks = [(match.start(), match.end()) for match in re.finditer(r"\S.*?(?=\n[ \t]*\n|\Z)", text, re.S)]
    rows = [(table["start"] + match.start(), table["start"] + match.end()) for table in tables
            for match in re.finditer(r"[^\n]+", text[table["start"]:table["end"]])]
    result = []
    for size in sizes:
        with patch.dict(INGESTION, {"chunkTargetCodePoints": size}):
            parts = list(chunks(text, structured=structured))
        starts = [start for start, _, _ in parts]

        def uncontained(spans):
            missed = 0
            for left, right in spans:
                index = bisect_right(starts, left) - 1
                missed += index < 0 or parts[index][1] < right
            return missed

        result.append({"target": size, "chunks": len(parts), "submittedCodePoints": sum(len(part) for _, _, part in parts),
                       "uncontainedBlocks": uncontained(blocks), "blocks": len(blocks),
                       "uncontainedTableRows": uncontained(rows), "tableRows": len(rows)})
    return result


def measure_source(sample, cache, sizes=()):
    start = perf_counter()
    text, locators = load(sample, cache)
    parsed = perf_counter()
    sections, tables = study_extraction.structure(text)
    groups = {section["id"]: section for section in sections if section["group"]}
    structured = sample["kind"] != "text"
    parts = [{"id": f"k{i}", "source_start": offset, "text": value}
             for i, (offset, _, value) in enumerate(chunks(text, structured=structured))]
    slots, exact, anchored = {}, 0, 0
    for part in parts:
        units = study_extraction.targets(text, part, sections, tables)
        slots.update(study_extraction.plan_chunk(part, units, groups, set()))
        for node in structure_recovery.unit_nodes(text, part, units, ()):
            for first, last, quote in node["anchors"]:
                anchored += 1
                exact += part["text"][first:last] == quote and 0 <= first < last <= len(part["text"])
    report = {"id": sample["id"], "split": sample["split"], "kind": sample["kind"],
              "parsedMs": round((parsed - start) * 1000, 2), "planMs": round((perf_counter() - parsed) * 1000, 2),
              "codePoints": len(text), "chunks": len(parts), "tables": len(tables), "exactAnchors": exact,
              "anchors": anchored, "coverageState": "text" if text.strip() else "empty"}
    if sizes:
        report["chunkArms"] = chunk_probe(text, tables, structured, sizes)
    if "cells" in sample:
        actual = {(member["name"], cell["label"], cell["name"]) for table in tables
                  for member in table["members"] for cell in member["cells"]}
        expected = {tuple(cell) for cell in sample["cells"]}
        report["cells"] = metric(expected, actual)
        report["missingCells"] = sorted(expected - actual)
        report["extraCells"] = sorted(actual - expected)
    if "parents" in sample:
        actual = {(slot["name"], slot["parent"]) for slot in slots.values() if slot["kind"] == "table"}
        report["parents"] = metric({tuple(pair) for pair in sample["parents"]}, actual)
    if "groups" in sample:
        report["groups"] = metric(set(sample["groups"]), {group["name"] for group in groups.values()})
    if "terms" in sample:
        planned = {study_extraction.key(slot["name"]) for slot in slots.values()}
        parents = {(study_extraction.key(slot["name"]), study_extraction.key(slot["parent"]))
                   for slot in slots.values() if slot["parent"]}
        report["planTerms"] = metric({study_extraction.key(name) for name in sample["terms"]}, planned)
        report["planParents"] = metric({tuple(map(study_extraction.key, pair)) for pair in sample["modelParents"]}, parents)
    if "pageOrder" in sample:
        page = sample["pageOrder"]["page"]
        ranges = [item for item in locators if item["page"] == page]
        region = text[ranges[0]["start"]:ranges[-1]["end"]] if ranges else ""
        pairs = sample["pageOrder"]["pairs"]
        report["readingOrder"] = order_score(region, pairs)
        with (cache / sample["file"]).open("rb") as source:
            raw_page = PdfReader(source).pages[page - 1]
            report["readingOrderArms"] = {}
            for mode in ("plain", "layout"):
                started = perf_counter()
                reading = raw_page.extract_text(extraction_mode=mode)
                report["readingOrderArms"][mode] = {**order_score(reading, pairs),
                                                    "pageExtractMs": round((perf_counter() - started) * 1000, 2)}
    if sample["kind"] == "pdf" and "parents" in sample:
        report["tableStructureArms"] = {"current": len(tables)}
        with (ROOT / "tests/fixtures" / sample["fixture"]).open("rb") as source:
            reader = PdfReader(source)
            for mode in ("plain", "layout"):
                content = normalize_source("\n\n".join(page.extract_text(extraction_mode=mode) for page in reader.pages))
                report["tableStructureArms"][mode] = len(study_extraction.structure(content)[1])
    return report


async def measure_model(samples, model, seed, repeat, report, save):
    api, adapter = Api(), MeasuredModels(seed=seed)
    schema = read_contract("study-extraction.schema.json")
    prompt = (CONTRACTS / "prompts/study-extraction.txt").read_text(encoding="utf-8") + "\n\nJSON Schema:\n" + compact(schema)
    profile = {"model": model, "preset": "ollama", "timeout_seconds": 90, "cold_start_timeout_seconds": 90}
    target = checked_endpoint(f"{OLLAMA}/v1", False)
    async with ClientSession() as session:
        async with session.get(f"{OLLAMA}/api/tags", timeout=10) as metadata:
            metadata.raise_for_status()
            tags = await metadata.json()
        installed = next((item for item in tags["models"] if item["name"] == model and not item.get("remote_model")), None)
        if not installed:
            raise ValueError("The pinned Ollama tag is unavailable on loopback.")
        async with session.get(f"{OLLAMA}/api/version", timeout=10) as response:
            response.raise_for_status()
            version = await response.json()
        observations = []
        report.update(model=model, digest=installed["digest"], quantization=installed["details"]["quantization_level"],
                      version=version["version"], seed=seed, maxOutputTokens=800, repeats=repeat,
                      plannedRequests=2 * repeat * len(samples), complete=False, cases=observations)
        save()
        for run in range(repeat):
            for index, sample in enumerate(samples):
                text = normalize_source(sample["text"])
                part = {"id": f'k-{sample["id"]}', "text": text, "source_start": 0}
                sections, tables = study_extraction.structure(text)
                groups = {section["id"]: section for section in sections if section["group"]}
                units = study_extraction.targets(text, part, sections, tables)
                plan = study_extraction.plan_chunk(part, units, groups, set())
                settings = {"outputLang": "auto", "revisionId": sample["id"]}
                for method in (("plain", "plan") if (index + run) % 2 == 0 else ("plan", "plain")):
                    envelope = study_extraction.envelope(text, part, units, settings, plan=plan if method == "plan" else None)
                    observation = {"id": sample["id"], "method": method, "run": run + 1}
                    try:
                        raw = await adapter.compatible_chat(profile, target, None, prompt, compact(envelope), schema, max_tokens=800)
                        result = study_extraction.validate(api, schema, json.loads(raw, object_pairs_hook=unique_keys),
                                                           text, part, units, sections, settings, (), plan=plan)
                        nodes = result["nodes"]
                        by_id = {node["localId"]: study_extraction.key(node["name"]) for node in nodes}
                        parents = set()
                        for node in nodes:
                            parent = node.get("parent")
                            matches = {by_id[value] for value in parent if value in by_id} if isinstance(parent, list) else (
                                {study_extraction.key(parent)} if parent else set())
                            if len(matches) == 1:
                                parents.add((study_extraction.key(node["name"]), next(iter(matches))))
                        observation.update(terms=metric({study_extraction.key(name) for name in sample["terms"]}, set(by_id.values())),
                                           parents=metric({tuple(map(study_extraction.key, pair)) for pair in sample["modelParents"]}, parents),
                                           labels=sorted(set(by_id.values())), parentPairs=sorted(parents), errors=result["errors"],
                                           exactAnchors=sum(len(node["anchors"]) for node in nodes))
                    except (AppError, ValueError) as error:
                        observation["error"] = getattr(error, "code", "MODEL_OUTPUT_INVALID")
                    observation["request"] = adapter.calls[-1]
                    observations.append(observation)
                    save()
        agreement = []
        for sample in samples:
            for method in ("plain", "plan"):
                comparable = [case for case in observations if case["id"] == sample["id"] and case["method"] == method
                              and "error" not in case]
                agreement.append({"id": sample["id"], "method": method, "scoredRuns": len(comparable),
                                  "terms": stability([set(case["labels"]) for case in comparable]),
                                  "parents": stability([{tuple(pair) for pair in case["parentPairs"]} for case in comparable])})
        report.update(complete=True, stability=agreement)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("source", "model"), default="source")
    parser.add_argument("--corpus", type=Path, default=GOLD)
    parser.add_argument("--cache", type=Path, default=ROOT / ".qa-workspace/document-quality/corpus")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunk-sizes", type=int, nargs="+", default=())
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    manifest = args.corpus.read_bytes()
    samples = json.loads(manifest)
    data = {"corpusSha256": sha256(manifest), "casesSha256": sha256(compact(samples).encode("utf-8")), "phase": args.phase}
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if any(size // 2 <= 120 for size in args.chunk_sizes):
        parser.error("--chunk-sizes must give the chunker room to advance past the text overlap")
    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output)

    if args.phase == "source":
        data["cases"] = [measure_source(sample, args.cache, args.chunk_sizes) for sample in samples]
    else:
        labeled = [sample for sample in samples if "terms" in sample]
        if not labeled:
            parser.error("--phase model requires a corpus with labeled terms")
        asyncio.run(measure_model(labeled, args.model, args.seed, args.repeats, data, save))
    save()
    print(args.output)


if __name__ == "__main__":
    main()
