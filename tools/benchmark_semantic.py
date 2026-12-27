"""Score semantic analysis on authored labels, with an opt-in live comparison."""

import argparse
import asyncio
import hashlib
import json
import math
import tempfile
from collections import defaultdict
from itertools import combinations, pairwise
from pathlib import Path
from statistics import mean
from time import perf_counter
from types import SimpleNamespace

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from apps.local import decision_policy as policy, semantic_decisions as decisions, semantic_units
from apps.local.contracts import Api, AppError, ROOT
from apps.local.parse_pdf import parse
from apps.local.semantic_analysis import SemanticAnalysis, decide, resolve
from apps.local.semantic_graph import draft_plan
from apps.local.sources import chunks, normalize_source
from apps.local.vault import seal
from tools.benchmark_jev import profile
from tools.benchmark_structure import MeasuredModels, scores, stability


GOLD = ROOT / "tests" / "fixtures" / "spec" / "semantic-gold.json"


def prepare(case):
    lines = [row[0] for row in case["rows"]]
    if case["format"] == "pdf":
        writer = PdfWriter()
        page = writer.add_blank_page(width=720, height=600)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):
                                                            DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        commands = []
        for index, line in enumerate(lines):
            x, y = 35 + 350 * (index // 2), 540 - 34 * (index % 2)
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            commands.append(f"BT /F1 9 Tf {x} {y} Td ({escaped}) Tj ET")
        stream.set_data("\n".join(commands).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        with tempfile.TemporaryDirectory(prefix="semantic-pdf-") as root:
            path = Path(root) / "two-column.pdf"
            writer.write(path)
            text = parse(path)["text"]
    else:
        formatted = "\n\n".join(lines)
        if case["format"] == "markdown":
            # One heading intentionally spans multiple gold regions and ideas.
            formatted = "# Study notes\n\n## Notes\n\n" + formatted
        text = normalize_source(formatted)
    parts = [{"id": str(i), "source_start": start, "text": snippet}
             for i, (start, _, snippet) in enumerate(chunks(text, structured=case["format"] != "text"))]
    units = semantic_units.source_units(text, parts)
    align = {}
    for i, line in enumerate(lines):
        match = [unit["id"] for unit in units if unit["text"] == line]
        if len(match) == 1:
            align[match[0]] = i
    return text, units, align


def links(groups):
    return {pair for group in groups for pair in combinations(sorted(group), 2)}


def metric(gold, predicted):
    return scores(len(gold & predicted), len(predicted), len(gold))


def edge_key(first, second, kind):
    if kind == "compares_with":
        first, second = sorted((first, second))
    return first, second, kind


def expected_choice(task, rows, edges, relation_kind=None):
    if task == "content":
        return "noise" if rows[0][1] is None else "content"
    first, second = rows
    if first[1] is None or second[1] is None:
        return None
    if task == "boundary":
        return "same_topic" if first[2] == second[2] else "new_topic"
    if task == "identity":
        return "same_idea" if first[1] == second[1] else "different_idea"
    if first[1] == second[1]:
        return None
    matches = []
    for source, kind, target in edges:
        if relation_kind and kind != relation_kind:
            continue
        if {source, target} == {first[1], second[1]}:
            direction = "_forward" if source == first[1] else "_reverse"
            matches.append(kind if kind == "compares_with" else kind + direction)
    return matches[0] if len(matches) == 1 else None if matches else "no_relation"


def calibration(case, align, records):
    """Score raw choices before thresholding, with ten equal-width confidence bins."""
    tasks = defaultdict(list)
    for key, record in records.items():
        task, *ids = key.split(":")
        kind = ids.pop() if task == "relation" and len(ids) == 3 else None
        rows = [case["rows"][align[key]] for key in ids if key in align]
        truth = expected_choice(task, rows, case["edges"], kind) if len(rows) == len(ids) else None
        tasks[task].append((record, truth))
    report = {}
    for task, items in tasks.items():
        bins, brier = defaultdict(list), []
        valid = [record for record, _ in items if record["status"] not in policy.PROTOCOL_ERRORS]
        for record, truth in items:
            probabilities = record.get("probabilities", {})
            if truth not in probabilities:
                continue
            confidence = probabilities[record["choice"]]
            bins[min(int(confidence * 10), 9)].append(confidence - int(record["choice"] == truth))
            brier.append(sum((p - int(label == truth)) ** 2 for label, p in probabilities.items()))
        report[task] = {
            "scored": len(brier), "unscored": len(items) - len(brier),
            "abstentionRate": mean(record["status"] != "accepted" for record in valid) if valid else None,
            "brier": mean(brier) if brier else None,
            "ece": sum(abs(sum(group)) for group in bins.values()) / len(brier) if brier else None,
        }
    return report


def score(case, units, align, candidates, result, written):
    rows = case["rows"]
    expected_ideas = defaultdict(set)
    for index, row in enumerate(rows):
        if row[1] is not None:
            expected_ideas[row[1]].add(index)
    content = set().union(*expected_ideas.values())
    predicted = {identifier: {align.get(member, len(rows) + int(member[1:])) for member in members}
                 for identifier, members in result["groups"].items() if identifier in written}
    owned = set().union(*predicted.values())
    expected_pairs = links(expected_ideas.values())
    candidate_rows = {tuple(sorted((align[units[a]["id"]], align[units[b]["id"]])))
                      for a, b in candidates if units[a]["id"] in align and units[b]["id"] in align}
    gold_noise = {i for i, row in enumerate(rows) if row[1] is None}
    predicted_noise = {align.get(unit, len(rows) + int(unit[1:]))
                       for unit, status in result["labels"].items() if status == "noise"}
    relevant = [(index, row[2]) for index, row in enumerate(rows) if row[2] is not None]
    gold_boundaries = {(i, j) for (i, first), (j, second) in pairwise(relevant) if first != second}
    boundary_output = {(align[a], align[b]) for (a, b), answer in result["boundaries"].items()
                       if a in align and b in align and answer == "new_topic" and align[a] in content and align[b] in content}
    ranked = sorted((-len(members & gold), node, label) for node, members in predicted.items()
                    for label, gold in expected_ideas.items() if members & gold)
    mapping, matched = {}, set()
    for _, node, label in ranked:
        if node not in mapping and label not in matched:
            mapping[node] = label
            matched.add(label)
    gold_edges = {edge_key(first, second, kind) for first, kind, second in case["edges"]}
    predicted_edges = {edge_key(mapping.get(a, a), mapping.get(b, b), kind)
                       for a, b, kind in result["edges"] if a in predicted and b in predicted}
    gold_regions = defaultdict(set)
    for index in content:
        gold_regions[rows[index][2]].add(index)
    gold_parent_pairs = links(gold_regions.values()) - expected_pairs
    predicted_parent_pairs = links(set().union(*(predicted.get(node, set()) for node in children))
                                   for parent, children in result.get("sections", {}).items() if parent in written)
    predicted_pairs = links(predicted.values())
    predicted_parent_pairs -= predicted_pairs
    return {
        "pairs": metric(expected_pairs, predicted_pairs),
        "falseMergeRate": len(predicted_pairs - expected_pairs) / len(predicted_pairs) if predicted_pairs else None,
        "candidateRecall": metric(expected_pairs, candidate_rows)["recall"],
        "boundaries": metric(gold_boundaries, boundary_output),
        "noise": metric(gold_noise, predicted_noise),
        "parentGroups": metric(gold_parent_pairs, predicted_parent_pairs),
        "relations": {kind: metric({x for x in gold_edges if x[2] == kind},
                                   {x for x in predicted_edges if x[2] == kind})
                      for kind in ("part_of", "prerequisite", "causes", "compares_with")},
        "lostContent": len(content - owned), "content": len(content),
        "unmatchedSourceUnits": len(rows) - len(align), "extraIdeasInsideSentences": sum(
            row[3] for row in rows if len(row) > 3),
        "partition": sorted(sorted(group) for group in predicted.values()),
    }


class BenchmarkModels(MeasuredModels):
    def record_usage(self, *_args, **_kwargs):
        pass


def engine_clients():
    primary, classifier = profile(True)
    models = BenchmarkModels({"classifier_connection": json.dumps(classifier["classifierConnection"])})
    extraction = SimpleNamespace(app=SimpleNamespace(models=models, contract=Api()), store=None)
    row = {"base_url": primary["baseUrl"], "model": primary["model"], "preset": primary["preset"],
           "schema_support": "unknown", "allow_insecure": primary["allowInsecure"],
           "timeout_seconds": 90, "cold_start_timeout_seconds": 180,
           "api_key": seal(primary["apiKey"]) if primary.get("apiKey") else None,
           "jev_key": seal(classifier["jevKey"])}
    clients = {name: SemanticAnalysis(extraction, {"notebook_id": ""}, {"semanticEngine": name})
               for name in ("llm", "jev")}
    for client in clients.values():
        client.heartbeat = lambda: row
    return clients, models


def choose(runs):
    eligible = {}
    for engine in ("jev", "llm"):
        cases = [r for r in runs if r["engine"] == engine and r["mode"] == "end-to-end" and r["split"] == "holdout"]
        if not cases or any(case.get("gaps") or case.get("errors") for case in cases):
            continue
        def mean_rate(samples, numerator, denominator):
            rates = []
            for number in (1, 2, 3):
                group = [item for item in samples if item["run"] == number]
                total = sum(denominator(item) for item in group)
                if not total:
                    return None
                rates.append(sum(numerator(item) for item in group) / total)
            return mean(rates)

        per_language = []
        for language in ("vi", "en"):
            samples = [r for r in cases if r["lang"] == language]
            recall = mean_rate(samples, lambda item: item["pairs"]["matched"], lambda item: item["pairs"]["expected"])
            loss = mean_rate(samples, lambda item: item["lostContent"], lambda item: item["content"])
            per_language.append(recall is not None and loss is not None and recall >= .70 and loss <= .05)
        precision = mean_rate(cases, lambda item: item["pairs"]["matched"], lambda item: item["pairs"]["predicted"])
        if all(per_language) and precision is not None:
            costs = [r["cost"] for r in cases]
            eligible[engine] = (precision, mean(costs) if all(c is not None for c in costs) else None,
                                mean(r["seconds"] for r in cases))
    if len(eligible) < 2:
        return next(iter(eligible), "experimental")
    a, b = eligible.values()
    if round(abs(a[0] - b[0]), 12) >= .05:
        return max(eligible, key=lambda key: eligible[key][0])
    if all(item[1] is not None for item in eligible.values()):
        return min(eligible, key=lambda key: eligible[key][1:])
    return "undetermined_cost"


async def benchmark(cases, args):
    clients, models = engine_clients() if args.live else ({}, None)
    runs, sources, topic_documents = [], [], defaultdict(list)
    for case in cases:
        if case["split"] != args.split:
            continue
        started = perf_counter()
        source, units, align = prepare(case)
        embedding = semantic_units.local_embeddings(units, args.workspace / "models" / "multilingual-e5-small")
        if args.live and embedding is None:
            raise ValueError("Install the local semantic model before running the live comparison.")
        pairs, similarity = semantic_units.candidates(units, embedding)
        fixed = decisions.rule_boundaries(units, similarity, embedded=embedding is not None)
        topic_documents[case["topic"]].append((case, units, align))
        prep_seconds = perf_counter() - started
        sources.append({"id": case["id"], "lang": case["lang"], "format": case["format"],
                        "retrieval": "embedding" if embedding is not None else "lexical",
                        "goldUnits": len(case["rows"]), "parsedUnits": len(units), "exactlyAligned": len(align),
                        "parserAnchors": sum(row[0] in source for row in case["rows"]),
                        "extraIdeasInsideSentences": sum(row[3] for row in case["rows"] if len(row) > 3),
                        "boundaryBaseline": score(case, units, align, pairs, {
                            "groups": {}, "labels": {}, "edges": [], "boundaries": fixed,
                        }, {})["boundaries"]})
        for engine, client in clients.items():
            for mode in ("end-to-end", "same-boundaries") if engine == "jev" else ("end-to-end",):
                for run in range(3):
                    models.calls.clear()
                    started = perf_counter()
                    result = await decide(units, pairs, similarity, engine, client.ask, embedded=True,
                                          fixed_boundaries=fixed if mode == "same-boundaries" else None)
                    _, _, subjects = draft_plan(result, {unit["id"]: unit for unit in units})
                    written = {}
                    writing_error = await client.write(subjects, case["lang"], written, lambda _: None)
                    costs = [call.get("usage", {}).get("cost") for call in models.calls]
                    total_cost = sum(costs) if costs and all(type(item) in (int, float) and math.isfinite(item)
                                                            and item >= 0 for item in costs) else None
                    latency = sorted(call["ms"] for call in models.calls)
                    runs.append({"id": case["id"], "lang": case["lang"], "split": case["split"], "engine": engine,
                                 "mode": mode, "run": run + 1, "seconds": prep_seconds + perf_counter() - started,
                                 "cost": total_cost, "acceptedNotes": len(written),
                                 "costPerNote": total_cost / len(written) if total_cost is not None and written else None,
                                 "p95RequestMs": latency[math.ceil(.95 * len(latency)) - 1] if latency else None,
                                 "calibration": calibration(case, align, result["decisions"]),
                                 "models": sorted({call["model"] for call in models.calls if call.get("model")}),
                                 "returnedModels": sorted({call["returnedModel"] for call in models.calls
                                                           if isinstance(call.get("returnedModel"), str)}),
                                 "calls": len(models.calls), "gaps": result["gaps"],
                                 "errors": result["errors"] + ([writing_error] if writing_error else []),
                                 **score(case, units, align, pairs, result, written)})
    repeats, case_runs = defaultdict(list), defaultdict(list)
    for run in runs:
        key = (run["id"], run["engine"], run["mode"])
        repeats[key].append({tuple(pair) for pair in run["partition"]})
        case_runs[key].append(run)
    averages = []
    for (identifier, engine, mode), records in case_runs.items():
        values = [{"precision": run["pairs"]["precision"], "recall": run["pairs"]["recall"],
                   "loss": run["lostContent"] / run["content"] if run["content"] else None,
                   "seconds": run["seconds"], "cost": run["cost"]} for run in records]
        averages.append({"id": identifier, "engine": engine, "mode": mode, **{
            field: mean(item[field] for item in values) if all(item[field] is not None for item in values) else None
            for field in values[0]
        }})
    return {"sources": sources, "runs": runs, "selection": choose(runs) if args.live else "not_measured",
            "averages": averages,
            "crossDocument": await cross_document(topic_documents, clients, args.workspace),
            "stability": [{"id": key[0], "engine": key[1], "mode": key[2], **stability(replicates)}
                          for key, replicates in repeats.items()]}


async def cross_document(topics, clients, workspace):
    results = []
    for topic, documents in topics.items():
        first, second = documents
        joined = []
        for case, units, align in (first, second):
            joined.extend({**unit, "id": f"{case['id']}_{unit['id']}", "gold": case["rows"][align[unit["id"]]][1]}
                          for unit in units if unit["id"] in align)
        split = sum(unit["id"].startswith(first[0]["id"] + "_") for unit in joined)
        embeddings = semantic_units.local_embeddings(joined, workspace / "models" / "multilingual-e5-small")
        candidates = set(semantic_units.cross_document_pairs(joined, split, embeddings))
        gold = {(a, b) for a in range(split) for b in range(split, len(joined))
                if joined[a]["gold"] is not None and joined[a]["gold"] == joined[b]["gold"]}
        result = {"topic": topic, "candidateRecall": metric(gold, candidates)["recall"], "runs": []}
        for engine, client in clients.items():
            for repeat in range(3):
                by_question = {decisions.question("identity", joined[a]["id"], joined[b]["id"])[0]: (a, b)
                               for a, b in sorted(candidates)}
                predicted, failures = set(), []
                items = list(by_question.items())
                for start in range(0, len(items), 12):
                    batch = dict(items[start:start + 12])
                    state = {"excerpts": [{key: joined[i][key] for key in ("id", "text", "context")}
                                          for i in sorted({i for pair in batch.values() for i in pair})]}
                    questions = dict(decisions.question("identity", joined[a]["id"], joined[b]["id"])
                                     for a, b in batch.values())
                    answers, error = await resolve(engine, client.ask, lambda _: state, questions)
                    predicted.update(batch[key] for key, record in answers.items()
                                     if policy.accepted(record) == "same_idea")
                    if error:
                        failures.append(error.code)
                        break
                    if any(record["status"] in policy.PROTOCOL_ERRORS for record in answers.values()):
                        failures.append("MODEL_OUTPUT_INVALID")
                result["runs"].append({"engine": engine, "run": repeat + 1, "failures": failures,
                                       **metric(gold, predicted)})
        results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send this authored corpus through the configured benchmark providers.")
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".chronoscribble-python")
    args = parser.parse_args()
    raw = GOLD.read_bytes()
    try:
        result = asyncio.run(benchmark(json.loads(raw), args))
    except (AppError, ValueError) as error:
        parser.exit(1, f"Semantic benchmark failed: {error}\n")
    print(json.dumps({"mode": "live" if args.live else "parser-and-boundary-baseline",
                      "corpusHash": hashlib.sha256(raw).hexdigest(), **result}, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
