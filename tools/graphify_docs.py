"""Build and audit the local documentation graph; never modify the spec bundle.

Semantic extraction is performed by the agent, not by this script. A build refuses
to reuse semantic results after their source content changes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "docs" / "spec"
OUT = ROOT / "graphify-out"
IDENTIFIER = re.compile(r"\b(?:ADR-\d{4}|(?:FR|QA|CON|SEC|WP|PB|D|G|T)-\d{2})\b")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def corpus():
    contracts = ROOT / "packages" / "contracts"
    return sorted({
        *BUNDLE.rglob("*.md"),
        BUNDLE / "manifest.json",
        *(ROOT / "docs" / "adr").glob("*.md"),
        *(ROOT / "tests" / "fixtures" / "spec").glob("*.json"),
        ROOT / "tests" / "fixtures" / "spec" / "README.md",
        *(p for p in contracts.rglob("*") if p.suffix in (".json", ".sql", ".txt")),
        ROOT / "tools" / "check-specs.py",
        ROOT / "tools" / "spec_checks.py",
        ROOT / "README.md",
        ROOT / "LICENSE",
    })


def relative(path):
    p = Path(str(path).replace("\\", "/"))
    if not p.is_absolute():
        p = ROOT / p
    return p.resolve().relative_to(ROOT).as_posix()


def fingerprints(files):
    return {relative(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def node_id(path, entity="file"):
    return slug(str(Path(relative(path)).with_suffix(""))) + "_" + slug(entity)


def stale(previous, current):
    return {
        "added": sorted(current.keys() - previous.keys()),
        "changed": sorted(k for k in current.keys() & previous.keys() if current[k] != previous[k]),
        "deleted": sorted(previous.keys() - current.keys()),
    }


def status():
    snapshot = OUT / "source-manifest.json"
    if not snapshot.exists() or not (OUT / "graph.json").exists():
        print("Local graph missing. See docs/development.md for the optional rebuild.")
        return 1
    saved = read_json(snapshot)
    diff = stale(saved["files"], fingerprints(corpus()))
    if any(diff.values()):
        print("STALE: refresh semantic extraction for added/changed files before using this graph.")
        print(json.dumps(diff, ensure_ascii=False, indent=2))
        return 1
    graph = read_json(OUT / "graph.json")
    print(f"CURRENT: {len(saved['files'])}/{len(saved['files'])} files match SHA-256; "
          f"{len(graph['nodes'])} nodes, {len(graph.get('links', []))} edges.")
    return 0


def structural(files, semantic):
    nodes, edges, sections, broken = {}, [], [], []
    known = {p.resolve(): p for p in files}
    text_by_path = {p: p.read_text(encoding="utf-8", errors="replace") for p in files}
    json_docs = {p: json.loads(text_by_path[p]) for p in files if p.suffix == ".json"}
    semantic_pointers = {(relative(n["source_file"]), n.get("source_location")): n["id"]
                         for n in semantic["nodes"] if str(n.get("source_location", "")).startswith("#/")}

    def add_node(path, entity, label, location="L1", **attrs):
        key = node_id(path, entity)
        nodes.setdefault(key, dict(id=key, label=label, file_type="document", source_file=str(path),
                                  source_location=location, _origin="docs_structure", **attrs))
        return key

    def edge(a, b, relation, path, location):
        if a != b:
            edges.append(dict(source=a, target=b, relation=relation, confidence="EXTRACTED",
                              confidence_score=1.0, source_file=str(path), source_location=location, weight=1.0))

    for p in files:
        file_node = add_node(p, "file", relative(p))
        text = text_by_path[p]
        if p.suffix == ".md":
            headings = [(i, m.group(2).strip()) for i, line in enumerate(text.splitlines(), 1)
                        if (m := re.match(r"^(#{1,6})\s+(.+)$", line))]
            lines = text.splitlines()
            for index, (line, label) in enumerate(headings):
                end = headings[index + 1][0] - 1 if index + 1 < len(headings) else len(lines)
                # Keep section occurrences distinct from semantic document roots
                # and from identically named sections elsewhere in the same file.
                section = add_node(p, f"section_{line}_{label}", f"{label} [section L{line}]", f"L{line}")
                edge(file_node, section, "contains", p, f"L{line}")
                sections.append((section, p, line, "\n".join(lines[line - 1:end])))
            for match in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text):
                url = unquote(match.group(1).strip().strip("<>"))
                if re.match(r"(?:[a-z]+:|#)", url, re.I):
                    continue
                target = (p.parent / url.split("#")[0]).resolve()
                location = f"L{text.count(chr(10), 0, match.start()) + 1}"
                if target in known:
                    edge(file_node, node_id(target), "references", p, location)
                elif not target.exists():
                    broken.append(dict(source=relative(p), location=location, target=url))
        elif p.suffix == ".json":
            data = json_docs[p]

            def pointer_node(target, fragment):
                if not fragment:
                    return node_id(target)
                value = json_docs[target]
                for part in fragment.lstrip("/").split("/"):
                    part = unquote(part).replace("~1", "/").replace("~0", "~")
                    value = value[int(part)] if isinstance(value, list) else value[part]
                key = semantic_pointers.get((relative(target), "#" + fragment))
                if key:
                    return key
                key = add_node(target, "json_pointer_" + fragment, "Schema " + fragment, "#" + fragment)
                edge(node_id(target), key, "contains", target, "#" + fragment)
                return key

            def walk(value, pointer=""):
                if isinstance(value, dict):
                    ref = value.get("$ref")
                    if isinstance(ref, str) and not re.match(r"[a-z]+:", ref, re.I):
                        name, _, fragment = ref.partition("#")
                        target = (p.parent / unquote(name)).resolve() if name else p
                        try:
                            if target not in json_docs:
                                raise KeyError(ref)
                            destination = pointer_node(target, fragment)
                            owner_pointer = pointer
                            owner = file_node
                            while owner_pointer:
                                candidate = semantic_pointers.get((relative(p), "#" + owner_pointer))
                                if candidate:
                                    owner = candidate
                                    break
                                owner_pointer = owner_pointer.rsplit("/", 1)[0]
                            edge(owner, destination, "references", p, "#" + pointer + "/$ref")
                        except (KeyError, IndexError, ValueError, TypeError):
                            broken.append(dict(source=relative(p), location="#" + pointer, target=ref))
                    for k, v in value.items():
                        walk(v, pointer + "/" + str(k).replace("~", "~0").replace("/", "~1"))
                elif isinstance(value, list):
                    for i, v in enumerate(value):
                        walk(v, pointer + "/" + str(i))
            walk(data)
        elif p.suffix == ".sql":
            # Local fallback: Graphify's optional tree_sitter_sql is not installed.
            tables = {}
            for match in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)", text, re.I):
                line = text.count("\n", 0, match.start()) + 1
                tables[match.group(1).lower()] = add_node(p, "table_" + match.group(1), match.group(1),
                                                        f"L{line}", file_type_override="sql_table")
                edge(file_node, tables[match.group(1).lower()], "contains", p, f"L{line}")
            for match in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)(.*?);", text, re.I | re.S):
                for target in re.findall(r"REFERENCES\s+(\w+)", match.group(2), re.I):
                    if target.lower() in tables:
                        edge(tables[match.group(1).lower()], tables[target.lower()], "references", p,
                             f"L{text.count(chr(10), 0, match.start()) + 1}")

    for item in semantic["nodes"]:
        source = (ROOT / relative(item["source_file"])).resolve()
        if source in known:
            edge(node_id(source), item["id"], "documents", source, item.get("source_location"))
    # Named IDs are explicit traceability, not fuzzy semantic similarity.
    identifiers = defaultdict(list)
    for item in semantic["nodes"]:
        match = IDENTIFIER.match(item["label"])
        if match:
            identifiers[match.group()].append(item)
    for section, p, line, content in sections:
        for identifier in sorted(set(IDENTIFIER.findall(content))):
            candidates = identifiers.get(identifier, [])
            # Prefer the machine-readable requirement/WP owner or the named authority doc.
            candidates = sorted(candidates, key=lambda n: (
                0 if "contracts/requirements.json" in relative(n["source_file"]) else
                1 if "contracts/work-packages.json" in relative(n["source_file"]) else 2,
                n["id"]))
            if candidates:
                edge(section, candidates[0]["id"], "references", p, f"L{line}")
    return dict(nodes=list(nodes.values()), edges=edges, hyperedges=[]), broken


def merge_and_validate(parts):
    nodes, edges, hyperedges = {}, {}, []
    for part in parts:
        for node in part.get("nodes", []):
            if node.get("source_file"):
                node = dict(node, source_file=relative(node["source_file"]))
            if match := re.match(r"^.*:(\d+)$", str(node.get("source_location", ""))):
                node = dict(node, source_location="L" + match.group(1))
            nodes.setdefault(node["id"], node)
        hyperedges.extend(part.get("hyperedges", []))
    # One edge per directed endpoint pair. Keep all underlying statements as evidence.
    for part in parts:
        for original in part.get("edges", []):
            e = dict(original)
            if e.get("source_file"):
                e["source_file"] = relative(e["source_file"])
            if match := re.match(r"^.*:(\d+)$", str(e.get("source_location", ""))):
                e["source_location"] = "L" + match.group(1)
            if e["source"] == e["target"]:
                continue
            if e["source"] not in nodes or e["target"] not in nodes:
                raise ValueError(f"Dangling endpoint: {e}")
            e.setdefault("confidence_score", 1.0 if e.get("confidence") == "EXTRACTED" else 0.75)
            key = (e["source"], e["target"])
            if key not in edges:
                edges[key] = e
            elif e != edges[key]:
                evidence = {k: e.get(k) for k in ("relation", "source_file", "source_location", "confidence", "confidence_score")}
                ev = edges[key].setdefault("additional_evidence", [])
                if evidence not in ev:
                    ev.append(evidence)
    for h in hyperedges:
        if any(n not in nodes for n in h.get("nodes", [])):
            raise ValueError(f"Dangling hyperedge: {h.get('id')}")
    return dict(nodes=[nodes[k] for k in sorted(nodes)], edges=[edges[k] for k in sorted(edges)], hyperedges=hyperedges,
                input_tokens=0, output_tokens=0,
                token_usage_note="Unavailable: this host does not expose sub-agent token usage; zeros are placeholders, not measured zero cost.")


def trace(identifier):
    if status():
        return 1
    graph = read_json(OUT / "graph.json")
    nodes = {n["id"]: n for n in graph["nodes"]}
    matches = [n for n in nodes.values() if re.match(re.escape(identifier) + r"\b", n["label"], re.I)]
    canonical = [n for n in matches if n.get("source_file", "").endswith(
        ("contracts/requirements.json", "contracts/work-packages.json", "spec/16-acceptance-testing.md"))]
    if canonical:
        matches = canonical
    if not matches:
        print(f"No exact named ID found: {identifier}")
        return 1
    for n in matches:
        print(f"\n{n['label']} [{n.get('source_file')} {n.get('source_location')}]")
        for e in graph.get("links", []):
            if n["id"] == e["source"] or n["id"] == e["target"]:
                source, target = nodes[e["source"]], nodes[e["target"]]
                print(f"  {source['label']} --{e.get('relation')}--> {target['label']} "
                      f"[{e.get('confidence')} {e.get('source_file')} {e.get('source_location')}]")
    return 0


def build(args):
    from graphify.analyze import god_nodes, surprising_connections
    from graphify.build import build_from_json
    from graphify.cluster import cluster, score_all
    from graphify.detect import save_manifest
    from graphify.diagnostics import diagnose_extraction, format_diagnostic_report
    from graphify.export import to_json, to_html
    from graphify.extract import extract
    from graphify.report import generate

    OUT.mkdir(exist_ok=True)
    files = corpus()
    current = fingerprints(files)
    baseline_path = OUT / "semantic-source.json"
    baseline = read_json(baseline_path) if baseline_path.exists() else {"nodes": [], "edges": [], "hyperedges": []}
    snapshot_path = OUT / "semantic-manifest.json"
    previous = read_json(snapshot_path) if snapshot_path.exists() else {}
    changed = set(stale(previous, current)["changed"] + stale(previous, current)["added"])
    supplied = [read_json(p) for p in args.semantic]
    supplied_sources = {relative(n["source_file"]) for part in supplied for n in part.get("nodes", [])}
    required = changed - {"LICENSE"}
    if missing := required - supplied_sources:
        raise ValueError("Fresh semantic extraction required before build: " + ", ".join(sorted(missing)))
    removed_ids = {n["id"] for n in baseline["nodes"]
                   if relative(n["source_file"]) in supplied_sources or relative(n["source_file"]) not in current}
    baseline = dict(nodes=[n for n in baseline["nodes"] if n["id"] not in removed_ids],
                    edges=[e for e in baseline["edges"] if e["source"] not in removed_ids and e["target"] not in removed_ids
                           and (not e.get("source_file") or relative(e["source_file"]) not in supplied_sources)],
                    hyperedges=[h for h in baseline.get("hyperedges", []) if not removed_ids.intersection(h.get("nodes", []))])
    semantic = merge_and_validate([baseline, *supplied])
    semantic_counts = Counter(n.get("source_file") for n in semantic["nodes"])
    if missing := set(current) - {"LICENSE"} - semantic_counts.keys():
        raise ValueError("Semantic coverage missing: " + ", ".join(sorted(missing)))
    structural_part, broken = structural(files, semantic)
    code = [p for p in files if p.suffix == ".py"]
    detection = {
        "files": {"code": [str(p) for p in code],
                  "document": [str(p) for p in files if p not in code and p.name != "LICENSE"]},
        "total_files": len(files),
        "total_words": sum(len(p.read_text(encoding="utf-8").split()) for p in files),
    }
    # Generic JSON AST emits unresolved, context-free $ref IDs. Use the exact
    # JSON-pointer resolver above for contracts and the native AST for Python.
    ast = extract(code, cache_root=ROOT, root=ROOT, parallel=False)
    ast_ids = {n["id"] for n in ast["nodes"]}
    for e in ast["edges"]:
        if e["target"] not in ast_ids and e["relation"] in ("imports", "imports_from"):
            ast["nodes"].append(dict(id=e["target"], label=e["target"], file_type="concept",
                                     source_file=e["source_file"], source_location=e.get("source_location"),
                                     rationale="External Python module named by an explicit import; module contents are outside this corpus."))
            ast_ids.add(e["target"])
    combined = merge_and_validate([ast, semantic, structural_part])
    G = build_from_json(combined, root=ROOT, directed=True)
    if not G.number_of_nodes():
        raise ValueError("Empty graph: refusing to overwrite existing artifacts")
    # Canonical insertion order also stabilizes directed -> undirected projection
    # before clustering; Python's randomized set order must not rename communities.
    stable_graph = type(G)()
    stable_graph.graph.update(G.graph)
    stable_graph.add_nodes_from((n, dict(G.nodes[n])) for n in sorted(G))
    stable_graph.add_edges_from((s, t, dict(d)) for s, t, d in sorted(G.edges(data=True), key=lambda e: (e[0], e[1])))
    G = stable_graph
    topology = dict(nodes=sorted(G), edges=sorted((s, t, d.get("relation"), d.get("weight", 1.0))
                                                for s, t, d in G.edges(data=True)))
    signature = hashlib.sha256(json.dumps(topology, sort_keys=True).encode()).hexdigest()
    partition_path = OUT / "communities.json"
    partition = read_json(partition_path) if partition_path.exists() else {}
    if partition.get("graph_signature") == signature:
        communities = {int(k): v for k, v in partition["communities"].items()}
    else:
        communities = cluster(G)
    cohesion = score_all(G, communities)
    labels = {}
    friendly = {
        "00-control-decisions-glossary": "Quyết định và thuật ngữ", "01-product-requirements": "Yêu cầu sản phẩm",
        "02-user-journeys-ux": "Hành trình người dùng", "03-system-architecture": "Kiến trúc local first",
        "04-domain-data-model": "Danh tính và invariant", "05-ingestion-provenance": "Nhập và truy nguồn",
        "06-qwen-extraction": "Model và kiểm chứng", "07-entity-resolution": "Gộp và hoàn tác",
        "08-diagrams-render-export": "Scene và xuất hình", "09-i18n-learning-quiz": "Song ngữ và học tập",
        "10-api-contract": "Hợp đồng API local", "11-jobs-consistency": "Jobs và nhất quán",
        "12-security-privacy": "Bảo mật và consent", "13-deployment-operations": "Vận hành và phục hồi",
        "14-open-source-commercial": "Nguồn mở và thương mại", "15-delivery-plan": "Kế hoạch thực thi",
        "16-acceptance-testing": "Yêu cầu và nghiệm thu", "17-traceability": "Truy vết yêu cầu",
        "18-risks-gates": "Rủi ro và cổng", "19-existing-code-migration": "Chuyển đổi dữ liệu",
        "20-integrations-extension": "MCP và extension", "README": "Hướng dẫn đặc tả",
        "openapi": "API notebook và nguồn", "quiz.openapi": "API quiz P2", "storage-v2": "Lưu trữ SQLite",
        "domain.schema": "Mô hình dữ liệu", "requirements": "Danh mục yêu cầu", "work-packages": "Work package và phụ thuộc",
        "integrations.schema": "Quyền tích hợp P3", "extraction.schema": "Hợp đồng extraction",
        "extraction-system": "Prompt đa provider", "request-and-repair": "Request và repair",
        "0006-model-providers": "Kết nối và quyền phân tích",
        "mcp-tools": "Công cụ MCP P3", "defaults": "Cấu hình và giới hạn", "spec_checks": "Kiểm tra hợp đồng",
        "manifest": "Inventory đặc tả", "backup-manifest.schema": "Backup và tính toàn vẹn",
        "graph-mqtt.valid": "MQTT và định danh", "quiz-question-public.valid": "Bảo vệ đáp án",
        "quiz-question-answer-leak.invalid": "Bảo vệ đáp án", "LICENSE": "Giấy phép dự án",
    }
    curated_path = OUT / "community-labels.json"
    curated = read_json(curated_path) if curated_path.exists() else {}
    for cid, members in communities.items():
        counts = Counter(G.nodes[n].get("source_file", "") for n in members)
        dominant = next((p for p, _ in counts.most_common() if p), "Project knowledge")
        signature = hashlib.sha256("\n".join(sorted(members)).encode()).hexdigest()
        stem = Path(dominant).stem
        labels[cid] = curated.get(signature, friendly.get(stem, stem.replace("-", " ").replace("_", " ").title()))
    analysis = dict(communities=communities, cohesion=cohesion, gods=god_nodes(G),
                    surprises=surprising_connections(G, communities))
    questions = [
        dict(type="traceability", question="FR-20 nối backup/restore với work package, nghiệm thu và các hợp đồng nào?",
             why="Truy từ requirement qua WP-13, T-20, đặc tả vận hành và backup manifest."),
        dict(type="cross_document", question="Evidence được kiểm chứng thế nào trước khi JSON extraction trở thành tri thức canonical?",
             why="Nối ingestion/provenance, extraction, entity resolution, domain invariants và fixtures."),
        dict(type="cross_document", question="ADR-0006 gắn quyền phân tích và API key với kết nối model thế nào?",
             why="Nối model settings, SEC-09/SEC-10, validation probe và ZIP portable."),
        dict(type="cross_document", question="Đổi SourceRevision ảnh hưởng thế nào tới job checkpoint và scene đã đóng băng?",
             why="Nối mô hình revision, jobs/consistency, scene dependencies và stale/update preview."),
    ]
    health = diagnose_extraction(combined, directed=True, root=ROOT)
    print(format_diagnostic_report(health))
    if not to_json(G, communities, str(OUT / "graph.json"), community_labels=labels):
        raise ValueError("Graphify shrink guard refused replacement; inspect changes before any force rebuild")
    write_json(partition_path, dict(graph_signature=signature, communities=communities))
    report = generate(G, communities, cohesion, labels, analysis["gods"], analysis["surprises"],
                      detection, {"input": 0, "output": 0}, str(ROOT), suggested_questions=questions)
    report = report.replace("- Token cost: 0 input · 0 output", "- Token usage/cost: unknown (host does not expose agent usage)")
    report = report.replace("## Import Cycles", "## Structural Cycles\n\nThe stock analyzer projects all same-file relationships; an entry here is not proof of a Python import cycle.")
    report += ("\n## Documentation coverage and limitations\n\n"
               f"{len(files)}/{len(files)} corpus files have structural nodes; {len(semantic_counts)}/{len(files)-1} "
               "specification files have semantic extraction. LICENSE has inventory coverage only.\n\n"
               "Token usage/cost: unknown. The host does not expose agent usage; numeric zeros in extraction sidecars are placeholders, "
               "not measured free execution. No separate provider API was called.\n\n"
               "Coverage counts file representation, not proof that every assertion was extracted. Read original source "
               "for decisions. The bundle describes the target and records implementation evidence by requirement. "
               "SQL table/foreign-key structure uses a local text parser because optional tree_sitter_sql is unavailable.\n\n"
               f"Broken local file references: {len(broken)}. See COVERAGE.md and coverage.json.\n")
    (OUT / "GRAPH_REPORT.md").write_text(report, encoding="utf-8")
    write_json(OUT / ".graphify_analysis.json", analysis | {"questions": questions})
    write_json(OUT / ".graphify_labels.json", {str(k): v for k, v in labels.items()})
    write_json(OUT / "graph-health.json", health)
    if G.number_of_nodes() > 5000:
        print("WARNING: over 5000 nodes; exporting aggregated community visualization.")
    to_html(G, communities, str(OUT / "graph.html"), community_labels=labels)
    counts = Counter(n.get("source_file") for _, n in G.nodes(data=True))
    rows = [dict(path=p, sha256=digest, nodes=counts[p], semantic_nodes=semantic_counts[p]) for p, digest in current.items()]
    coverage = dict(files=len(files), structurally_covered=sum(r["nodes"] > 0 for r in rows),
                    semantic_files=len(semantic_counts), broken_references=broken, inventory=rows)
    write_json(OUT / "coverage.json", coverage)
    md = ["# Documentation coverage", "", "Run `python tools/graphify_docs.py status` before trusting the graph.", "",
          f"Structural coverage: **{coverage['structurally_covered']}/{len(files)}**. Semantic coverage: "
          f"**{len(semantic_counts)}/{len(files)-1}** spec files. LICENSE is inventory only.", "",
          "File coverage does not imply extraction of every statement. Consult source evidence; phases and target specifications are not implemented behavior.", "",
          "| File | Nodes | Semantic nodes | SHA-256 |", "|---|---:|---:|---|"]
    md.extend(f"| [{r['path']}](../{r['path']}) | {r['nodes']} | {r['semantic_nodes']} | `{r['sha256']}` |" for r in rows)
    bundle_manifest = read_json(BUNDLE / "manifest.json")
    listed = {r["path"] for r in bundle_manifest["files"]}
    extras = sorted(p.relative_to(BUNDLE).as_posix() for p in files if p.is_relative_to(BUNDLE)
                    and p.relative_to(BUNDLE).as_posix() not in listed
                    and p != BUNDLE / "manifest.json")
    md += ["", "## Bundle manifest inventory gap", "", "Static files absent from the bundle manifest: "
           + (", ".join(f"`{p}`" for p in extras) if extras else "none") + ".",
           "", "## Broken local file references", "", json.dumps(broken, ensure_ascii=False, indent=2) if broken else "None.", ""]
    (OUT / "COVERAGE.md").write_text("\n".join(md), encoding="utf-8")
    write_json(OUT / "semantic-source.json", semantic)
    write_json(OUT / "semantic-manifest.json", {k: v for k, v in current.items() if k != "LICENSE"})
    write_json(OUT / "source-manifest.json", dict(built_at=datetime.now(timezone.utc).isoformat(), files=current))
    write_json(OUT / ".graphify_extract.json", combined)
    write_json(OUT / ".graphify_detect.json", detection)
    # Stamp actual semantic coverage as well as deterministic structural inputs.
    manifest_files = {k: list(v) for k, v in detection["files"].items()}
    manifest_files["document"] = sorted(set(manifest_files.get("document", [])) | {str(ROOT / p) for p in semantic_counts})
    save_manifest(manifest_files, root=ROOT, scan_corpus={str(p) for p in files})
    (OUT / ".graphify_root").write_text(str(ROOT), encoding="utf-8")
    (OUT / ".graphify_python").write_text(sys.executable, encoding="utf-8")
    write_json(OUT / "cost.json", dict(input_tokens=None, output_tokens=None, api_cost=None,
                                      note=combined["token_usage_note"], separate_provider_api_calls=0))
    print(f"Built {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, {len(communities)} communities; "
          f"coverage {coverage['structurally_covered']}/{len(files)} files, semantic {len(semantic_counts)}/{len(files)-1}.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Compare every corpus file with its saved SHA-256; no Graphify dependency")
    tracer = sub.add_parser("trace", help="Exact named ID and direct evidence, avoiding broad CLI token matches")
    tracer.add_argument("identifier", help="For example FR-20, WP-13 or T-20")
    builder = sub.add_parser("build", help="Rebuild using cached semantic extraction, refusing changed semantic sources")
    builder.add_argument("--semantic", nargs="*", default=[], help="New semantic extraction JSON chunks")
    args = parser.parse_args()
    try:
        if args.command == "status":
            return status()
        return trace(args.identifier) if args.command == "trace" else build(args)
    except (ValueError, OSError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
