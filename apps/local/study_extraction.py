import json
import re
from collections import defaultdict
from itertools import pairwise

from markdown_it import MarkdownIt

from .contracts import compact, new_id, require
from .parse_pdf import normalize_text
from .sources import sha256


MARKDOWN = MarkdownIt("commonmark").enable("table")
NUMBER = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s+)")
BOILERPLATE = re.compile(r"^(?:bộ\s+\d+\s*/|câu hỏi ôn tập|review questions|table of contents)", re.I)
GENERIC = re.compile(r"^(?:tổng quan|giới thiệu|kết luận|so sánh nhanh|luồng hoạt động|overview|introduction|conclusion|quick comparison|workflow)\b", re.I)
TABLE_PIPE = re.compile(r"(?<!\\)\|")
FRONT_MATTER = re.compile(r"\A---[ \t]*\n(?=\s*[\w-]+[ \t]*:).*?\n(?:---|\.\.\.)[ \t]*(?:\n|$)", re.S)
CRITERIA = {"tiêu chí", "criterion", "criteria", "aspect", "feature", "attribute"}
LABELED_ITEM = re.compile(r"^ {0,3}[-+*]\s+\*\*([^*\n]{2,120}?):?\*\*:?\s*")
LOCAL_ID = re.compile(r"[a-z0-9_]{1,40}")
DEFINITION_LIMIT = 480
SOURCE_NOTE_LIMIT = 2000
SOURCE_DRAFT_VERSION = 2


def key(name):
    return " ".join(normalize_text(name).casefold().split())


def heading_name(label):
    if label.casefold().endswith(" là gì?"):
        return label[:-len(" là gì?")].rstrip()
    base, _, gloss = label.rpartition(" (")
    return base if base and gloss.endswith(")") and " " in gloss else label


def heading_aliases(sections):
    names = defaultdict(list)
    for section in sections:
        if section["group"]:
            for name in {key(section["name"]), key(section.get("fullName", section["name"]))}:
                names[name].append(section)
    return {name: matches[0] for name, matches in names.items() if len(matches) == 1}


def with_recovered_sections(text, sections, outline):
    if any(section["group"] for section in sections):
        return sections
    sections = [dict(section) for section in sections]
    source_ids = {f"b{section['start']}": section for section in sections}
    for entry in outline["entries"]:
        if entry["origin"] != "jev" or entry["needsReview"] or entry["start"] >= entry["end"]:
            continue
        name = text[entry["start"]:entry["end"]].strip()
        if not name or GENERIC.match(name):
            continue
        parent = source_ids.get(entry["parentId"])
        item = {"id": entry["id"], "name": name, "start": entry["start"],
                "body": max(entry["bodyStart"], entry["end"]), "end": len(text),
                "parent": parent["id"] if parent else None, "depth": parent["depth"] + 1 if parent else 1,
                "group": True, "ignored": False, "title": False, "inferred": True}
        sections.append(item)
        source_ids[item["id"]] = item
    sections.sort(key=lambda section: section["start"])
    for first, second in pairwise(sections):
        first["end"] = second["start"]
    return sections


def table_row(raw, origin):
    origin += len(raw) - len(raw.lstrip())
    raw = raw.strip()
    if not raw:
        return []
    pipes = [match.start() for match in TABLE_PIPE.finditer(raw)]
    start = 1 if pipes and pipes[0] == 0 else 0
    end = len(raw) - 1 if pipes and pipes[-1] == len(raw) - 1 else len(raw)
    boundaries = [start - 1, *(pos for pos in pipes if start <= pos < end), end]
    cells = []
    for left, right in pairwise(boundaries):
        segment = raw[left + 1:right]
        value = segment.strip()
        position = origin + left + 1 + len(segment) - len(segment.lstrip())
        cells.append({"name": value, "start": position, "end": position + len(value)})
    return cells


def structure(text):
    # MarkdownIt counts LF line boundaries in normalized text.
    offsets = [0, *(line.end() for line in re.finditer("\n", text)), len(text)]
    prefix = FRONT_MATTER.match(text)
    # Preserve every source offset, including line numbers, when skipping metadata.
    structure_text = re.sub(r"[^\n]", " ", prefix[0]) + text[prefix.end():] if prefix else text
    tokens = MARKDOWN.parse(structure_text)
    sections, tables, stack = [], [], []
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            start, body = (offsets[line] for line in token.map)
            full_name = NUMBER.sub("", tokens[i + 1].content.strip())
            name = heading_name(full_name)
            depth = int(token.tag[1])
            ignored = bool(BOILERPLATE.match(name))
            title = not sections and depth == 1 and not NUMBER.match(tokens[i + 1].content.strip())
            while stack and stack[-1]["depth"] >= depth:
                stack.pop()
            parent = stack[-1]["id"] if stack else None
            if sections:
                sections[-1]["end"] = start
            item = {"id": f"h{start}", "name": name, "fullName": full_name, "start": start, "body": body, "end": len(text),
                    "depth": depth, "parent": parent, "group": bool(not title and not ignored and not GENERIC.match(name)),
                    "ignored": ignored, "title": title}
            sections.append(item)
            stack.append(item)
        if token.type == "list_item_open" and token.level == 1 and stack and stack[-1]["group"]:
            start = offsets[token.map[0]]
            line = text[start:offsets[token.map[0] + 1]]
            label = LABELED_ITEM.match(line)
            if label and len(label[1].split()) >= 2:
                parent = stack[-1]
                sections[-1]["end"] = start
                full_name = label[1].rstrip(": ")
                sections.append({"id": f"h{start}", "name": heading_name(full_name), "fullName": full_name,
                                 "start": start, "body": start + label.end(), "end": len(text),
                                 "depth": parent["depth"] + 1, "parent": parent["id"], "group": True,
                                 "ignored": False, "title": False})
        if token.type == "table_open":
            first, last = token.map
            rows = []
            for line in range(first, last):
                if line == first + 1:
                    continue
                cells = table_row(text[offsets[line]:offsets[line + 1]], offsets[line])
                if rows:
                    width = len(rows[0])
                    cells = (cells + [{"name": "", "start": offsets[line], "end": offsets[line]}] * width)[:width]
                rows.append(cells)
            if len(rows) >= 2 and len(rows[0]) >= 2:
                axis = key(rows[0][0]["name"].strip("*_ "))
                columns = not axis or axis in CRITERIA
                labels = rows[0][1:] if columns else [row[0] for row in rows[1:]]
                members = []
                for j, label in enumerate(labels, 1):
                    label_name = label["name"].strip("*_ ")
                    if not label_name:
                        continue
                    entries = ((row[0], row[j]) for row in rows[1:]) if columns else zip(rows[0][1:], rows[j][1:])
                    cells = [{**cell, "label": criterion["name"].strip("*_ ")} for criterion, cell in entries if cell["name"]]
                    members.append({**label, "name": label_name, "cells": cells,
                                    "ranges": [(cell["start"], cell["end"]) for cell in cells]})
                owner = sections[-1] if sections and not sections[-1]["ignored"] and not sections[-1]["title"] else None
                if owner and len(members) > 1:
                    owner["group"] = True
                tables.append({"id": f"t{offsets[first]}", "start": offsets[first], "end": offsets[last],
                               "header": text[offsets[first]:offsets[first + 1]].strip(), "members": members,
                               "parent": owner["id"] if owner and owner["group"] else None})
    return sections, tables


def targets(text, chunk, sections, tables):
    first, last = chunk["source_start"], chunk["source_start"] + len(chunk["text"])
    units = []
    for section in sections:
        start, end = max(first, section["body"]), min(last, section["end"])
        if not section["ignored"] and start < end and re.search(r"[^\W_]", text[start:end]):
            units.append({"id": section["id"], "name": section["name"], "start": start, "end": end})
    for table in tables:
        if not (table["start"] < last and table["end"] > first):
            continue
        for i, member in enumerate(table["members"]):
            ranges = [(max(first, a), min(last, b)) for a, b in member["ranges"] if first < b and a < last]
            if ranges:
                units.append({"id": f'{table["id"]}_{i}', "name": member["name"], "start": ranges[0][0],
                              "end": ranges[-1][1], "ranges": ranges, "header": table["header"],
                              "origin": member["start"], "parent": table["parent"],
                              "cells": [{**cell, "start": max(first, cell["start"]), "end": min(last, cell["end"]),
                                         "name": text[max(first, cell["start"]):min(last, cell["end"])].strip()}
                                        for cell in member["cells"] if first < cell["end"] and cell["start"] < last]})
    return units


def plan_chunk(chunk, units, groups, existing_slots):
    first, last = chunk["source_start"], chunk["source_start"] + len(chunk["text"])
    slots = {}
    for group in groups.values():
        if group["start"] < last and first < group["end"]:
            slots[group["id"]] = {"name": group["name"], "kind": "heading",
                                  "aliases": {key(group["name"]), key(group.get("fullName", group["name"]))},
                                  "ranges": [(group["start"], group["end"])], "origin": group["start"],
                                  "parent": groups.get(group["parent"], {}).get("name")}
    for unit in units:
        if unit.get("ranges"):
            slots[unit["id"]] = {"name": unit["name"], "kind": "table", "aliases": {key(unit["name"])}, "ranges": unit["ranges"],
                                 "origin": unit["origin"], "parent": groups.get(unit["parent"], {}).get("name")}
    for identifier, slot in slots.items():
        slot["action"] = "attach" if identifier in existing_slots or slot["origin"] < first else "create"
    return slots


def matching_slots(node, offset, slots):
    name = key(node["name"])
    matches = set()
    for start, end, _ in node["anchors"]:
        suitable = [(right - left, identifier) for identifier, slot in slots.items() if name in slot["aliases"]
                    for left, right in slot["ranges"] if left <= offset + start and offset + end <= right]
        if suitable:
            shortest = min(length for length, _ in suitable)
            matches.update(identifier for length, identifier in suitable if length == shortest)
    return matches


def locate(text, quote, chunk, unit):
    quote = normalize_text(quote)
    if not quote.strip() or "\ufffd" in quote:
        return None
    first = chunk["source_start"]
    end = first + len(chunk["text"])
    start = text.find(quote, first, end)
    if start == -1:
        return None
    if text.find(quote, start + 1, end) >= 0:
        if not unit:
            return None
        # A selected table member can have several separate cells on the same page.
        scopes = unit.get("ranges", [(unit["start"], unit["end"])])
        candidates = set()
        for left, right in scopes:
            found = text.find(quote, left, right)
            while found >= 0:
                candidates.add(found)
                found = text.find(quote, found + 1, right)
        if len(candidates) != 1:
            return None
        start = candidates.pop()
    return start - first, start - first + len(quote), quote


def shorten(value, limit):
    if len(value) <= limit:
        return value
    prefix = value[:limit - 1]
    boundary = prefix.rfind(" ")
    return (prefix[:boundary] if boundary >= limit // 2 else prefix).rstrip() + "…"


def validate(api, schema, raw, text, chunk, units, sections, settings, known, *, restrict=False, known_names=(), plan=None):
    known = set(known)
    by_unit = {unit["id"]: unit for unit in units}
    api_validator = api.validator(schema)
    require(isinstance(raw, dict) and raw.keys() == set(schema["required"])
            and isinstance(raw.get("nodes"), list) and isinstance(raw.get("relations"), list)
            and len(raw["nodes"]) <= 25 and len(raw["relations"]) <= 40
            and raw.get("lang") in ("vi", "en") and settings["outputLang"] in ("auto", raw["lang"])
            and isinstance(raw.get("warnings"), list), 422, "MODEL_OUTPUT_INVALID", "Invalid extraction envelope.")
    nodes, relations, errors = [], [], []
    references = defaultdict(set, {value: {value} for value in known})
    reserved = known | {node.get("localId") for node in raw["nodes"] if isinstance(node, dict)
                        and isinstance(node.get("localId"), str)}
    new_ids = set()
    rejected_ids = set()
    first = chunk["source_start"]
    names = {key(section["name"]) for section in sections
             if section["ignored"] or section["title"] or GENERIC.match(section["name"])}
    table_names = {key(unit["name"]) for unit in units if unit.get("ranges")}
    scopes = [span for unit in units for span in unit.get("ranges", [(unit["start"], unit["end"])])]
    node_schema = api_validator.evolve(schema=schema["properties"]["nodes"]["items"])
    edge_schema = api_validator.evolve(schema=schema["properties"]["relations"]["items"])
    for original in raw["nodes"]:
        if not isinstance(original, dict) or not isinstance(original.get("localId"), str):
            errors.append("MODEL_NODE_INVALID")
            continue
        node = dict(original)
        model_id = node["localId"]
        if not LOCAL_ID.fullmatch(model_id) or model_id in known or model_id in new_ids:
            identifier = "r_" + sha256(compact([model_id, node.get("name"), node.get("quotes"), node.get("definition"),
                                                node.get("md"), node.get("kind"), node.get("parent"), node.get("blockId")]))[:28]
            while identifier in reserved or identifier in new_ids:
                identifier = "r_" + sha256(identifier)[:28]
            node["localId"] = identifier
        if isinstance(node.get("definition"), str) and isinstance(node.get("md"), str):
            definition, md = node["definition"].strip(), node["md"].strip()
            if len(definition) > DEFINITION_LIMIT and definition not in md:
                md = f"{definition}\n\n{md}" if md else definition
            node["definition"], node["md"] = shorten(definition, DEFINITION_LIMIT), shorten(md, 600)
        if not node_schema.is_valid(node):
            errors.append("MODEL_NODE_INVALID")
            rejected_ids.add(model_id)
            continue
        name = normalize_text(node["name"]).strip()
        if key(name) in names or BOILERPLATE.match(name):
            continue
        definition, md = node["definition"].strip(), node["md"].strip()
        anchors = [locate(text, quote, chunk, by_unit.get(node["blockId"])) for quote in node["quotes"]]
        if (not name or (name not in chunk["text"] and key(name) not in table_names)
                or not all(anchors) or (md and not definition)
                or (restrict and not all(any(a <= first + start and first + end <= b for a, b in scopes)
                                         for start, end, _ in anchors))
                or (definition and all(key(anchor[2]) == key(name) for anchor in anchors))):
            errors.append("MODEL_EVIDENCE_INVALID")
            rejected_ids.add(model_id)
            continue
        node = {**node, "name": name, "definition": definition, "md": md, "anchors": anchors}
        if plan and len(matching_slots(node, first, plan)) > 1:
            errors.append("MODEL_EVIDENCE_INVALID")
            rejected_ids.add(model_id)
            continue
        new_ids.add(node["localId"])
        references[model_id].add(node["localId"])
        nodes.append(node)
    names_in_scope = {key(name) for name in known_names} | {key(node["name"]) for node in nodes}

    def endpoint(value):
        if value in rejected_ids:
            return None
        if value in references:
            return sorted(references[value])
        return value if key(value) in names_in_scope else None

    for node in nodes:
        parent = node.get("parent")
        if parent:
            node["parent"] = endpoint(parent)
            if not node["parent"] or node["parent"] == [node["localId"]] or (
                isinstance(node["parent"], str) and key(parent) == key(node["name"])
            ):
                node["parent"] = None
                errors.append("MODEL_RELATION_INVALID")
    for edge in raw["relations"]:
        if not edge_schema.is_valid(edge):
            errors.append("MODEL_RELATION_INVALID")
            continue
        start, end = endpoint(edge["fromLocalId"]), endpoint(edge["toLocalId"])
        if not start or not end or (start == end and (isinstance(start, str) or len(start) == 1)):
            errors.append("MODEL_RELATION_INVALID")
            continue
        relations.append({**edge, "fromLocalId": start, "toLocalId": end})
    warnings = [warning.strip()[:300] for warning in raw["warnings"][:20] if isinstance(warning, str)]
    return {"nodes": nodes, "relations": relations, "lang": raw["lang"], "warnings": warnings, "errors": errors}


def missing_units(nodes, units, offset):
    return [unit for unit in units if not any(
        (not unit.get("ranges") or key(node["name"]) == key(unit["name"]))
        and any(a <= offset + start and offset + end <= b
                for start, end, _ in node["anchors"] for a, b in unit.get("ranges", [(unit["start"], unit["end"])]))
        for node in nodes
    )]


def envelope(text, chunk, units, settings, *, supplement=None, known=(), errors=(), known_names=(), plan=None):
    first, last = chunk["source_start"], chunk["source_start"] + len(chunk["text"])
    requested = units if supplement is None else supplement
    descriptors = [{"id": u["id"], "name": u["name"], "start": u["start"] - first,
                    "end": u["end"] - first, **({"tableHeader": u["header"]} if "header" in u else {})}
                   for u in requested]
    body = {"task": "extract" if supplement is None else "supplement",
            "settings": {"outputLang": settings["outputLang"]},
            "chunk": {"id": chunk["id"], "sourceRevisionId": settings["revisionId"]},
            "units": descriptors}
    if plan is not None:
        requested_ids = {unit["id"] for unit in requested}
        body["nodePlan"] = [{"blockId": identifier, **{field: slot[field] for field in ("name", "parent", "action")}}
                            for identifier, slot in plan.items() if supplement is None or identifier in requested_ids]
        body["nodePlan"].extend({"blockId": unit["id"], "name": None, "parent": None, "action": "propose"}
                                for unit in requested if unit["id"] not in plan)
        if not body["nodePlan"] and supplement is None:
            body["nodePlan"].append({"blockId": None, "name": None, "parent": None, "action": "propose"})
    body["knownNodes"] = [{"localId": name, "name": name} for name in known_names]
    if supplement is None:
        body["chunk"]["text"] = text[first:last]
    else:
        spans = sorted({span for u in supplement for span in u.get("ranges", [(u["start"], u["end"])])})
        merged = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        body["chunk"]["text"] = "\n\n".join(text[start:end] for start, end in merged)
        body["knownNodes"].extend({"localId": node["localId"], "name": node["name"]} for node in known)
        body["errors"] = sorted(set(errors))
    return body

def fingerprint(name, anchor):
    return sha256(compact([key(name), key(anchor[2])]))


def save_quote(store, notebook, chunk, anchor):
    first, last, quote = anchor
    saved = store.one("SELECT id FROM evidence WHERE chunk_id=? AND start_cp=? AND end_cp=? "
                      "AND review_status<>'rejected' ORDER BY id LIMIT 1", chunk, first, last)
    if saved:
        return saved[0]
    identifier = new_id()
    store.run("INSERT INTO evidence VALUES (?,?,?,?,?,?,'exact','pending',NULL,NULL,1)",
              identifier, notebook, chunk, first, last, quote)
    return identifier


def record_name_edits(store, notebook, concept, before, after):
    # Track the field, never a copy of a personal title. Removing a translation
    # is an edit too, so a subsequent run must not silently put it back.
    for lang in before.keys() | after.keys():
        if before.get(lang) != after.get(lang):
            store.run("""INSERT INTO concept_name_edits(notebook_id,concept_id,lang)
                         VALUES (?,?,?) ON CONFLICT(concept_id,lang) DO NOTHING""", notebook, concept, lang)


def refresh_draft_name(store, notebook, concept, lang, name):
    if store.one("SELECT 1 FROM concept_name_edits WHERE concept_id=? AND lang=?", concept, lang):
        return
    labels = json.loads(store.one("SELECT names_json FROM concepts WHERE id=?", concept)[0])
    if labels.get(lang) == name:
        return
    # Older/direct writers may have changed the display name without a marker.
    # Check against the old draft before inserting the replacement.
    if lang in labels and not store.one("""SELECT 1 FROM concept_contents
            WHERE concept_id=? AND lang=? AND name=? AND origin='extracted' AND review_status='pending'""",
            concept, lang, labels[lang]):
        record_name_edits(store, notebook, concept, {}, {lang: labels[lang]})
        return
    labels[lang] = name
    store.run("UPDATE concepts SET names_json=? WHERE id=? AND notebook_id=?", compact(labels), concept, notebook)


def save_node(store, notebook, chunk, node, lang, level, scope=None, *, citations=None, semantic=False):
    anchors = node["anchors"]
    name = node["name"]
    meaningful = [anchor for anchor in anchors if key(anchor[2]) != key(name)]
    same_chunk = f'{chunk}:{key(name)}'
    exact = [fingerprint(name, anchor) for anchor in meaningful]
    occurrence = f'{same_chunk}:{anchors[0][0]}'
    stop = compact([*exact, occurrence])
    scoped = store.all("""
        SELECT c.id FROM study_identity i JOIN concepts c ON c.id=i.concept_id
        WHERE c.notebook_id=? AND c.status='active' AND i.fingerprint=? LIMIT 2
    """, notebook, scope) if scope else []
    scope_prefix = scope.rsplit(":", 1)[0] + ":*" if scope else None
    matches = scoped if semantic else scoped or store.all("""
        SELECT DISTINCT c.id FROM study_identity i JOIN concepts c ON c.id=i.concept_id
        WHERE c.notebook_id=? AND c.status='active' AND i.fingerprint IN (SELECT value FROM json_each(?))
          AND NOT EXISTS (SELECT 1 FROM study_identity x WHERE x.concept_id=c.id
                          AND x.fingerprint GLOB ? AND x.fingerprint<>?)
    """, notebook, stop, scope_prefix, scope)
    if not matches and not scope:
        first, last, _ = anchors[0]
        matches = store.all("""
            SELECT DISTINCT c.id FROM study_identity i JOIN concepts c ON c.id=i.concept_id
            JOIN concept_mentions m ON m.concept_id=c.id JOIN evidence e ON e.id=m.evidence_id
            WHERE c.notebook_id=? AND c.status='active' AND i.fingerprint=?
            AND e.chunk_id=? AND e.start_cp<? AND e.end_cp>?
        """, notebook, same_chunk, chunk, last, first)
    identifier = matches[0][0] if len(matches) == 1 else None
    evidence = ({save_quote(store, notebook, chunk, anchor) for anchor in anchors}
                if citations is None else set(citations))
    previous = None
    if identifier:
        previous = store.one("""
            SELECT cc.id FROM concept_contents cc JOIN study_content sc ON sc.content_id=cc.id
            WHERE cc.concept_id=? AND cc.lang=? AND cc.origin='extracted' AND cc.summary=? AND sc.markdown=?
            AND (?=0 OR cc.name=?)
            AND (SELECT count(*) FROM concept_content_evidence x WHERE x.content_id=cc.id)=?
            AND NOT EXISTS (SELECT 1 FROM concept_content_evidence x WHERE x.content_id=cc.id
                            AND x.evidence_id NOT IN (SELECT value FROM json_each(?)))
            ORDER BY cc.review_status='accepted' DESC,cc.review_status='rejected' DESC,cc.id LIMIT 1
        """, identifier, lang, node["definition"], node["md"], semantic, name, len(evidence), compact(sorted(evidence)))
    status = "explained" if node["definition"] else "mentioned_only"
    if not identifier:
        identifier = new_id()
        store.run("INSERT INTO concepts VALUES (?,?,?,?,'active',NULL,NULL,NULL,1)",
                  identifier, notebook, compact({lang: name}), status)
    if previous:
        if scope:
            store.run("INSERT OR IGNORE INTO study_identity VALUES (?,?)", identifier, scope)
        return identifier, previous[0]
    if semantic and matches:
        refresh_draft_name(store, notebook, identifier, lang, name)
    content = new_id()
    store.run("INSERT INTO concept_contents VALUES (?,?,?,?,?,?,?,'extracted','pending',NULL,NULL)",
              content, notebook, identifier, lang, name, node["definition"], status)
    store.run("INSERT INTO study_content VALUES (?,?,?,?)", content, node["kind"], level, node["md"])
    for print_key in {*exact, same_chunk, occurrence, f"name:{key(name)}"}:
        store.run("INSERT OR IGNORE INTO study_identity VALUES (?,?)", identifier, print_key)
    if scope:
        store.run("INSERT OR IGNORE INTO study_identity VALUES (?,?)", identifier, scope)
    for evidence_id in evidence:
        store.run("INSERT INTO concept_content_evidence VALUES (?,?,?)", notebook, content, evidence_id)
        store.run("INSERT OR IGNORE INTO concept_mentions VALUES (?,?,?)", notebook, identifier, evidence_id)
    store.run("""UPDATE concepts SET preferred_content_id=CASE WHEN preferred_content_id IS NULL THEN ?
               ELSE preferred_content_id END, content_status=CASE WHEN ?='explained' THEN 'explained'
               ELSE content_status END, revision=revision+1 WHERE id=?""", content, status, identifier)
    return identifier, content


LABELS = {
    "includes": {"vi": "bao gồm", "en": "includes"},
    "prerequisite": {"vi": "là nền tảng cho", "en": "prerequisite for"},
    "uses": {"vi": "sử dụng", "en": "uses"},
    "alternative": {"vi": "thay thế", "en": "alternative to"},
    "leads_to": {"vi": "dẫn đến", "en": "leads to"},
    "example_of": {"vi": "là ví dụ của", "en": "example of"},
    "related": {"vi": "liên quan", "en": "related to"},
    "causes": {"vi": "gây ra", "en": "causes"},
    "compares_with": {"vi": "so sánh với", "en": "compares with"},
}


def save_edge(store, notebook, chunk, first, second, edge_type, note="", evidence=(), *, structural=None):
    if first == second:
        return None
    if edge_type in ("alternative", "compares_with"):
        first, second = sorted((first, second))
    structural = bool(evidence) if structural is None else structural
    previous = store.all("""
        SELECT sc.claim_id,sc.note FROM relations r JOIN relation_claims c ON c.relation_id=r.id
        JOIN study_claims sc ON sc.claim_id=c.id LEFT JOIN semantic_relations sr ON sr.claim_id=sc.claim_id
        WHERE r.notebook_id=? AND r.from_concept_id=? AND r.to_concept_id=?
        AND COALESCE(sr.type,sc.type)=? AND sc.chunk_id=? AND sc.structural=?
        ORDER BY c.review_status='accepted' DESC,c.review_status='rejected' DESC,c.id
    """, notebook, first, second, edge_type, chunk, int(structural))
    for claim_id, previous_note in previous:
        if previous_note != note:
            continue
        existing = {row[0] for row in store.all(
            "SELECT evidence_id FROM relation_claim_evidence WHERE claim_id=?", claim_id)}
        if existing == set(evidence):
            return claim_id
    relation = store.one("""
        SELECT r.id FROM relations r JOIN relation_claims c ON c.relation_id=r.id
        JOIN study_claims sc ON sc.claim_id=c.id LEFT JOIN semantic_relations sr ON sr.claim_id=sc.claim_id
        WHERE r.notebook_id=? AND r.from_concept_id=? AND r.to_concept_id=?
        AND COALESCE(sr.type,sc.type)=? LIMIT 1
    """, notebook, first, second, edge_type)
    identifier = relation[0] if relation else new_id()
    if not relation:
        sql_type = {"causes": "leads_to", "compares_with": "other", "example_of": "other",
                    "related": "other"}.get(edge_type, edge_type)
        store.run("INSERT INTO relations VALUES (?,?,?,?,?,?,1)", identifier, notebook, first, second,
                  sql_type, compact(LABELS[edge_type]))
    claim = new_id()
    store.run("INSERT INTO relation_claims VALUES (?,?,?,?,'pending',NULL,NULL)",
              claim, notebook, identifier, "stated" if structural else "inferred")
    stored_type = {"causes": "leads_to", "compares_with": "related"}.get(edge_type, edge_type)
    store.run("INSERT INTO study_claims VALUES (?,?,?,?,?)", claim, chunk, stored_type, note, int(structural))
    if edge_type != stored_type:
        store.run("INSERT INTO semantic_relations VALUES (?,?)", claim, edge_type)
    for evidence_id in set(evidence):
        store.run("INSERT INTO relation_claim_evidence VALUES (?,?,?)", notebook, claim, evidence_id)
    return claim


def remove_claims(store, claims, *, deleting_source=False):
    for claim in claims:
        previous = store.one("""SELECT relation_id FROM relation_claims WHERE id=?
                              AND (? OR (origin<>'user' AND review_status='pending'))""", claim, deleting_source)
        if not previous:
            continue
        store.run("DELETE FROM relation_claim_evidence WHERE claim_id=?", claim)
        store.run("DELETE FROM relation_claims WHERE id=?", claim)
        store.run("DELETE FROM relations WHERE id=? AND NOT EXISTS "
                  "(SELECT 1 FROM relation_claims WHERE relation_id=?)", previous[0], previous[0])


def live_occurrences(store, notebook, revision):
    return store.all("""
        SELECT cc.concept_id, cc.name, e.id AS evidence_id, e.chunk_id,
               k.source_start+e.start_cp AS start, k.source_start+e.end_cp AS end
        FROM chunks k JOIN evidence e ON e.chunk_id=k.id
        JOIN concept_content_evidence ce ON ce.evidence_id=e.id
        JOIN concept_contents cc ON cc.id=ce.content_id
        JOIN concepts c ON c.id=cc.concept_id
        WHERE k.source_revision_id=? AND k.notebook_id=? AND c.status='active'
          AND cc.origin='extracted' AND cc.review_status<>'rejected' AND e.review_status<>'rejected'
        ORDER BY start,end,cc.concept_id
    """, revision, notebook)


def structural_edges(store, notebook, revision, sections):
    rows = live_occurrences(store, notebook, revision)
    kept = set()
    headings = {}
    for section in sections:
        if not section["group"]:
            continue
        heading = next((row for row in rows if section["start"] <= row["start"] < section["body"]
                        and key(row["name"]) == key(section["name"])), None)
        if heading:
            headings[section["id"]] = heading
    for section in sections:
        if section["ignored"]:
            continue
        head = headings.get(section["id"])
        parent = headings.get(section["parent"])
        inferred = section.get("inferred", False)
        if head and parent:
            kept.add(save_edge(store, notebook, head["chunk_id"], parent["concept_id"], head["concept_id"],
                               "includes", evidence=(parent["evidence_id"], head["evidence_id"]), structural=not inferred))
        if head:
            children = {}
            for child in rows:
                if section["body"] <= child["start"] < section["end"]:
                    children.setdefault(child["concept_id"], child)
            for child in children.values():
                kept.add(save_edge(store, notebook, child["chunk_id"], head["concept_id"], child["concept_id"],
                                   "includes", evidence=(head["evidence_id"], child["evidence_id"]), structural=not inferred))
    remove_claims(store, [row[0] for row in store.all("""
        SELECT sc.claim_id FROM study_claims sc JOIN chunks k ON k.id=sc.chunk_id
        WHERE k.source_revision_id=? AND sc.structural=1
    """, revision) if row[0] not in kept])


def clear_obsolete(store, notebook, chunk, keep_contents, keep_claims, *, legacy_drafts=False):
    previous = store.all("""
        SELECT DISTINCT cc.id,cc.concept_id FROM evidence e
        JOIN concept_content_evidence ce ON ce.evidence_id=e.id
        JOIN concept_contents cc ON cc.id=ce.content_id
        LEFT JOIN study_content sc ON sc.content_id=cc.id
        WHERE e.chunk_id=? AND cc.origin='extracted' AND cc.review_status='pending'
          AND (?=0 OR (e.quote=sc.markdown AND cc.summary=substr(sc.markdown,1,160)))
    """, chunk, legacy_drafts)
    affected = set()
    for content, concept in previous:
        if content in keep_contents:
            continue
        affected.add(concept)
        store.run("DELETE FROM concept_content_evidence WHERE content_id=? "
                  "AND evidence_id IN (SELECT id FROM evidence WHERE chunk_id=?)", content, chunk)
        if not store.one("SELECT 1 FROM concept_content_evidence WHERE content_id=?", content):
            store.run("UPDATE concepts SET preferred_content_id=NULL WHERE preferred_content_id=?", content)
            store.run("DELETE FROM concept_contents WHERE id=?", content)
    if not legacy_drafts:
        remove_claims(store, [row[0] for row in store.all(
            "SELECT claim_id FROM study_claims WHERE chunk_id=? AND structural=0", chunk) if row[0] not in keep_claims])
    historical = [] if legacy_drafts else store.all("""
        SELECT DISTINCT c.id FROM relation_claims c JOIN relation_claim_evidence x ON x.claim_id=c.id
        JOIN evidence e ON e.id=x.evidence_id
        LEFT JOIN study_claims sc ON sc.claim_id=c.id
        WHERE e.chunk_id=? AND c.origin<>'user' AND c.review_status='pending' AND sc.claim_id IS NULL
    """, chunk)
    for claim, in historical:
        store.run("DELETE FROM relation_claim_evidence WHERE claim_id=? "
                  "AND evidence_id IN (SELECT id FROM evidence WHERE chunk_id=?)", claim, chunk)
        if not store.one("SELECT 1 FROM relation_claim_evidence WHERE claim_id=?", claim):
            remove_claims(store, [claim])
    for concept in affected:
        store.run("""
            DELETE FROM concept_mentions WHERE concept_id=? AND evidence_id IN (SELECT id FROM evidence WHERE chunk_id=?)
            AND NOT EXISTS (SELECT 1 FROM concept_contents cc JOIN concept_content_evidence x ON x.content_id=cc.id
                            WHERE cc.concept_id=? AND x.evidence_id=concept_mentions.evidence_id)
        """, concept, chunk, concept)
        remaining = store.one("""SELECT id,content_status FROM concept_contents WHERE concept_id=?
                               AND review_status<>'rejected' ORDER BY origin='user' DESC,
                               review_status='accepted' DESC,content_status='explained' DESC,id LIMIT 1""", concept)
        existing = store.one("SELECT user_note,preferred_content_id FROM concepts WHERE id=?", concept)
        if not remaining and not existing["user_note"] and not store.one(
                "SELECT 1 FROM concept_mentions WHERE concept_id=?", concept):
            claims = store.all("""SELECT c.id FROM relation_claims c JOIN relations r ON r.id=c.relation_id
                                WHERE r.notebook_id=? AND (r.from_concept_id=? OR r.to_concept_id=?)""",
                               notebook, concept, concept)
            if not claims and not store.one("SELECT 1 FROM concept_name_edits WHERE concept_id=?", concept):
                store.run("UPDATE concepts SET status='deleted',revision=revision+1 WHERE id=?", concept)
                continue
        if remaining:
            store.run("UPDATE concepts SET preferred_content_id=COALESCE(preferred_content_id,?),"
                      "content_status=?,revision=revision+1 WHERE id=?", remaining[0], remaining[1], concept)
        else:
            store.run("UPDATE concepts SET content_status='mentioned_only',revision=revision+1 WHERE id=?", concept)
