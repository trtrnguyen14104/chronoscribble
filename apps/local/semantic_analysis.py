"""Semantic analysis shares the source, candidates, validation and writer across engines."""

import asyncio
import json
from collections import defaultdict
from itertools import pairwise

from . import semantic_decisions as decisions, semantic_topics, semantic_units, structure_recovery, study_extraction
from .contracts import CONTRACTS, AppError, compact, read_contract, require, unique_keys
from .model_settings import checked_endpoint
from .sources import sha256
from .vault import unseal


SCHEMAS = {task: read_contract(f"semantic-{task}.schema.json") for task in ("decisions", "writing")}
PROMPTS = {task: (CONTRACTS / "prompts" / f"semantic-{task}.txt").read_text(encoding="utf-8") + "\n" + compact(schema)
           for task, schema in SCHEMAS.items()}
MODEL_BATCH = 12
WRITING_BATCH = 6


def lookup_matches(before, after, same_revision):
    """Only replay review when an old node has one exact, unique ownership match."""
    by_units = defaultdict(list)
    key = "ranges" if same_revision else "signatures"
    for new_id, item in after.items():
        if item["kind"] == "idea":
            by_units[compact(item[key])].append(new_id)
    counts = defaultdict(int)
    for item in before.values():
        counts[compact(item[key])] += 1
    return {old_id: matches[0] for old_id, item in before.items()
            if item["kind"] == "idea" and counts[compact(item[key])] == 1
            and len(matches := by_units[compact(item[key])]) == 1}


def source_groups(units, groups, edges, boundaries):
    region, regions = None, defaultdict(list)
    parented = {a for a, _, kind in edges if kind == "part_of"}
    for i, unit in enumerate(units):
        identifier = unit["id"]
        if i == 0 or boundaries.get((units[i - 1]["id"], identifier)) == "new_topic":
            region = identifier
        if identifier in groups and identifier not in parented:
            regions[region].append(identifier)
    return {f"g{start}": child_ids for start, child_ids in regions.items() if len(child_ids) > 1}


def draft_plan(analysis, by_id):
    definitions = {leader: {"members": members, "kind": "idea"} for leader, members in analysis["groups"].items()}
    edges = list(analysis["edges"])
    for parent, children in analysis["sections"].items():
        members = [member for child in children for member in definitions[child]["members"]]
        definitions[parent] = {"members": members, "kind": "group"}
        edges.extend((child, parent, "part_of") for child in children)
    subjects = [{"id": leader, "role": definition["kind"],
                 "excerpts": [{"text": by_id[key]["text"], "context": by_id[key]["context"]}
                              for key in definition["members"][:8]]}
                for leader, definition in definitions.items()]
    return definitions, edges, subjects


async def decide(units, pairs, scores, engine, ask, *, embedded, boundary_threshold=None, checkpoint=None,
                 fixed_boundaries=None):
    """Resolve the same prepared candidate set with typed questions for either engine."""
    saved = {} if checkpoint is None else checkpoint[0]
    positions = {unit["id"]: i for i, unit in enumerate(units)}
    ids = list(positions)
    pair_ids = [(ids[i], ids[j]) for i, j in pairs]
    rank = {pair: scores.get(indices, 0) for pair, indices in zip(pair_ids, pairs)}
    boundaries = decisions.rule_boundaries(units, scores, embedded=embedded, threshold=boundary_threshold)
    errors = []

    async def collect(task, candidates):
        requested = [decisions.question(task, *item) for item in candidates]
        size = semantic_units.BATCH_SIZE if task == "content" else MODEL_BATCH
        for offset in range(0, len(requested), size):
            questions = {key: value for key, value in requested[offset:offset + size] if key not in saved}
            if not questions:
                continue
            state = decisions.excerpt_state(units, positions, questions, boundaries)
            try:
                answers = await ask(state, questions)
            except AppError as error:
                errors.append(error.code)
                break
            saved.update({identifier: answer for identifier, answer in answers.items()
                          if identifier in questions and answer in questions[identifier]["criteria"]
                          and answer != "uncertain"})
            if checkpoint:
                checkpoint[1](saved)
        return {item: saved.get(decisions.question(task, *item)[0], "uncertain") for item in candidates}

    if fixed_boundaries is not None:
        boundaries = fixed_boundaries
    elif engine == "jev":
        boundaries = await collect("boundary", list(pairwise(ids)))
    labels = {key[0]: value for key, value in (await collect("content", [(key,) for key in ids])).items()}
    eligible = [pair for pair in pair_ids if all(labels[key] == "content" for key in pair)]
    identity = await collect("identity", eligible)
    groups = decisions.group_ideas(ids, labels, identity, rank)
    owner = {key: leader for leader, members in groups.items() for key in members}
    group_pairs = sorted({tuple(sorted((owner[a], owner[b]), key=positions.__getitem__)) for a, b in eligible
                          if owner[a] != owner[b]})
    for a, b in eligible:
        pair = tuple(sorted((owner[a], owner[b]), key=positions.__getitem__))
        rank[pair] = max(rank.get(pair, 0), rank[(a, b)])
    relation_answers = await collect("relation", group_pairs)
    edges = decisions.relationships(relation_answers, groups, rank)
    sections = source_groups(units, groups, edges, boundaries)
    return {"groups": groups, "labels": labels, "boundaries": boundaries, "edges": edges, "sections": sections,
            "errors": errors, "identity": identity, "relations": relation_answers}


class SemanticAnalysis:
    def __init__(self, extraction, job, data):
        self.extraction = extraction
        self.store = extraction.store
        self.job = job
        self.data = data
        self.engine = data["semanticEngine"]
        self.notebook = job["notebook_id"]

    def current(self):
        return self.extraction.check_current(self.job, self.data)

    def heartbeat(self):
        row = self.current()
        self.store.run("UPDATE jobs SET lease_until=? WHERE id=?", self.extraction.lease(), self.job["id"])
        return row

    async def model(self, task, payload):
        row = self.heartbeat()
        models = self.extraction.app.models
        target = checked_endpoint(row["base_url"], row["allow_insecure"])
        key = unseal(row["api_key"]) if row["api_key"] else None
        schema = SCHEMAS[task] if row["schema_support"] == "supported" else None
        try:
            raw = await models.compatible_chat(row, target, key, PROMPTS[task], compact(payload), schema)
        except AppError as error:
            if error.code != "MODEL_REQUEST_REJECTED" or schema is None:
                raise
            raw = await models.compatible_chat(self.heartbeat(), target, key, PROMPTS[task], compact(payload))
        try:
            value = json.loads(raw, object_pairs_hook=unique_keys)
        except (ValueError, RuntimeError, RecursionError) as error:
            raise AppError(502, "MODEL_OUTPUT_INVALID", "The semantic response was invalid.") from error
        require(self.extraction.app.contract.validator(SCHEMAS[task]).is_valid(value), 502,
                "MODEL_OUTPUT_INVALID", "The semantic response had an invalid shape.")
        return value

    async def ask(self, state, questions):
        if self.engine == "jev":
            raw = await self.extraction.app.models.classifier_answers(self.heartbeat(), {
                "state": state, "questions": questions,
            })
            answers = {}
            for identifier, question in questions.items():
                label, score = structure_recovery.choice(raw, identifier, question["criteria"])
                if label and (label == "different_idea" or score >= decisions.JEV_THRESHOLDS[identifier.split(":")[0]]):
                    answers[identifier] = label
            return answers
        raw = await self.model("decisions", {"task": "semantic_decisions", "state": state, "questions": questions})
        answers = defaultdict(list)
        for item in raw["answers"]:
            answers[item["id"]].append(item["choice"])
        return {identifier: values[0] for identifier, values in answers.items() if len(values) == 1}

    async def write(self, subjects, language, saved, checkpoint):
        pending = [subject for subject in subjects if subject["id"] not in saved]
        error_code = None
        for offset in range(0, len(pending), WRITING_BATCH):
            batch = pending[offset:offset + WRITING_BATCH]
            requested = {item["id"] for item in batch}
            try:
                result = await self.model("writing", {"task": "semantic_write", "outputLang": language, "ideas": batch})
            except AppError as error:
                error_code = error.code
                break
            by_id = defaultdict(list)
            for note in result["notes"]:
                if note["id"] in requested and note["title"].strip() and note["summary"].strip():
                    by_id[note["id"]].append(note)
            saved.update({key: values[0] for key, values in by_id.items() if len(values) == 1})
            checkpoint(saved)
        return error_code

    async def run(self, text, chunks):
        units = semantic_units.source_units(text, chunks)
        root = self.store.root / "models" / "multilingual-e5-small"
        embeddings = await asyncio.to_thread(semantic_units.local_embeddings, units, root)
        pairs, scores = await asyncio.to_thread(semantic_units.candidates, units, embeddings)
        self.current()
        stored = json.loads(chunks[0]["result_json"]).get("semantic", {})
        saved, rendered = stored.get("answers", {}), stored.get("notes", {})

        def checkpoint():
            self.current()
            self.store.run("UPDATE study_chunks SET result_json=json_set(result_json,'$.semantic',json(?)) WHERE chunk_id=?",
                           compact({"answers": saved, "notes": rendered}), chunks[0]["id"])

        self.extraction.set_progress(self.job["id"], "semantic_decisions", 0, len(chunks))
        analysis = await decide(units, pairs, scores, self.engine, self.ask, embedded=embeddings is not None,
                                checkpoint=(saved, lambda _: checkpoint()))
        by_id = {unit["id"]: unit for unit in units}
        definitions, edges, subjects = draft_plan(analysis, by_id)
        language = self.extraction.analysis_language(self.data["outputLang"], text)
        # A retry can change membership after unresolved judgments have been answered.
        hashes = {leader: sha256(compact(item)) for leader, item in definitions.items()}
        by_leader = {key: rendered[signature] for key, signature in hashes.items() if signature in rendered}

        def checkpoint_notes(notes):
            rendered.update({hashes[key]: value for key, value in notes.items()})
            checkpoint()

        self.extraction.set_progress(self.job["id"], "semantic_writing", 0, len(chunks))
        error = await self.write(subjects, language, by_leader, checkpoint_notes)
        missing = {key for key, label in analysis["labels"].items() if label == "uncertain"}
        missing.update(key for leader, definition in definitions.items()
                       if definition["kind"] == "idea" and leader not in by_leader for key in definition["members"])
        complete = not (missing or analysis["errors"] or error
                        or len(by_leader) != len(definitions))
        pending = [unit for unit in units if unit["id"] in missing]
        candidates = await self.topic_candidates(analysis["groups"], by_id, by_leader, root) if complete else []
        with self.store.transaction():
            self.current()
            previous = self.store.one("SELECT * FROM semantic_sources WHERE source_id=?", self.data["sourceId"])
            if complete or (not self.data.get("replace") and not self.data.get("replacesRevisionId")):
                self.publish(chunks, definitions, by_leader, by_id, edges, language, previous, complete,
                             candidates)
            self.finish(chunks, pending, complete, (analysis["errors"] or [error or "COVERAGE_INCOMPLETE"])[0],
                        embeddings is not None)

    def finish(self, chunks, pending, complete, code, embedded):
        pending_by_chunk = defaultdict(list)
        for unit in pending:
            pending_by_chunk[unit["chunkId"]].append(unit)
        for chunk in chunks:
            if complete:
                self.store.run("UPDATE study_chunks SET state='complete',result_json='{}' WHERE chunk_id=?", chunk["id"])
            else:
                excerpts = [{"start": unit["start"] - chunk["source_start"],
                             "end": unit["end"] - chunk["source_start"], "text": unit["text"]}
                            for unit in pending_by_chunk[chunk["id"]]]
                self.store.run("""UPDATE study_chunks SET state='partial',result_json=
                               json_set(result_json,'$.code',?,'$.unclassified',json(?)) WHERE chunk_id=?""",
                               code, compact(excerpts), chunk["id"])
        result = {"kind": "studyAnalysis", "complete": complete, "semanticEngine": self.engine,
                  "semanticCandidates": "embedding" if embedded else "lexical"}
        self.extraction.sources.finish_job(self.job["id"], result, total=len(chunks))
        self.extraction.set_progress(self.job["id"], "complete", len(chunks) if complete else 0, len(chunks))

    async def topic_candidates(self, groups, by_id, notes, root):
        rows = self.store.all("""SELECT a.topic_id,b.source_id,ss.nodes_json,t.text
            FROM topic_sources a JOIN topics p ON p.id=a.topic_id AND p.status='active'
            JOIN topic_sources b ON b.topic_id=a.topic_id AND a.source_id<>b.source_id
            JOIN semantic_sources ss ON ss.source_id=b.source_id
            JOIN sources s ON s.id=b.source_id AND s.status='ready' AND s.active_revision_id=ss.revision_id
            JOIN source_texts t ON t.revision_id=ss.revision_id
            WHERE a.notebook_id=? AND a.source_id=? ORDER BY a.topic_id,b.source_id LIMIT 64""",
            self.notebook, self.data["sourceId"])
        pooled = defaultdict(dict)
        for row in rows:
            for item in json.loads(row["nodes_json"]).values():
                if item["kind"] != "idea" or item["id"] in pooled[row["topic_id"]]:
                    continue
                start, end = item["ranges"][0]
                pooled[row["topic_id"]][item["id"]] = {"id": item["id"], "text": row["text"][start:end], "context": ""}
        current = [{**by_id[key], "context": notes[key]["title"]} for key in groups if key in notes]
        candidates = []
        for topic, existing in pooled.items():
            excerpts = [*current, *existing.values()]
            embeddings = await asyncio.to_thread(semantic_units.local_embeddings, excerpts, root)
            between = await asyncio.to_thread(semantic_units.cross_document_pairs, excerpts, len(current), embeddings)
            for offset in range(0, len(between), MODEL_BATCH):
                batch = between[offset:offset + MODEL_BATCH]
                questions = dict(decisions.question("identity", excerpts[a]["id"], excerpts[b]["id"]) for a, b in batch)
                state = {"excerpts": [excerpts[index] for index in sorted({i for pair in batch for i in pair})]}
                try:
                    answers = await self.ask(state, questions)
                except AppError:
                    return candidates
                candidates.extend((topic, *key.split(":")[1:], label) for key, label in answers.items()
                                  if label in ("same_idea", "different_idea"))
        return candidates

    def publish(self, chunks, definitions, notes, by_id, edges, language, previous, complete, candidates):
        revision, source = self.data["revisionId"], self.data["sourceId"]
        before = json.loads(previous["nodes_json"]) if previous else {}
        chunk_by_id = {chunk["id"]: chunk for chunk in chunks}

        def signature(key):
            return sha256(compact([by_id[key]["text"].strip(), by_id[key]["context"]]))

        planned = {key: {**item, "ranges": [[by_id[member]["start"], by_id[member]["end"]] for member in item["members"]],
                         "signatures": [signature(member) for member in item["members"]]}
                   for key, item in definitions.items() if key in notes}
        matches = lookup_matches(before, planned, bool(previous and previous["revision_id"] == revision))
        by_new = {value: key for key, value in matches.items()}
        now, contents, claims = {}, set(), set()
        for key, item in sorted(planned.items(), key=lambda entry: (min(entry[1]["ranges"]), entry[0])):
            anchors = []
            for member in item["members"]:
                unit = by_id[member]
                source_chunk = chunk_by_id[unit["chunkId"]]
                offset = source_chunk["source_start"]
                quote = (unit["start"] - offset, unit["end"] - offset, unit["text"])
                require(source_chunk["text"][quote[0]:quote[1]] == quote[2], 409,
                        "SOURCE_CONTENT_UNAVAILABLE", "A semantic citation does not match its immutable source chunk.")
                anchors.append((unit["chunkId"], quote))
            chunk, anchor = anchors[0]
            written = notes[key]
            node = {"name": written["title"].strip(), "definition": written["summary"].strip(),
                    "md": written["markdown"].strip(), "kind": "concept", "anchors": [anchor]}
            scope = before[by_new[key]]["scope"] if key in by_new else f"semantic:{source}:{revision}:{key}:{sha256(compact(item['ranges']))[:12]}"
            evidence = [study_extraction.save_quote(self.store, self.notebook, found_chunk, quote)
                        for found_chunk, quote in anchors]
            # Group summaries project child evidence without owning those ranges.
            identifier, content = study_extraction.save_node(self.store, self.notebook, chunk, node, language,
                1 if item["kind"] == "group" else 2, scope, citations=evidence, semantic=True)
            now[key] = {**item, "id": identifier, "scope": scope, "chunkId": chunk, "evidenceId": evidence[0]}
            contents.add(content)
        prepared = []
        for a, b, kind in edges:
            if a not in now or b not in now:
                continue
            left, right = now[a], now[b]
            edge_type = kind
            if kind == "part_of":
                left, right, edge_type = right, left, "includes"
            prepared.append((left, right, edge_type))
        if complete:
            desired = {(left["id"], right["id"], edge_type) for left, right, edge_type in prepared}
            obsolete = self.store.all("""SELECT sc.claim_id,r.from_concept_id,r.to_concept_id,
                         COALESCE(sr.type,sc.type) type
                FROM study_claims sc JOIN chunks k ON k.id=sc.chunk_id
                JOIN relation_claims c ON c.id=sc.claim_id JOIN relations r ON r.id=c.relation_id
                LEFT JOIN semantic_relations sr ON sr.claim_id=sc.claim_id
                WHERE k.notebook_id=? AND k.source_revision_id IN (?,?)""",
                self.notebook, revision, self.data.get("replacesRevisionId", revision))
            study_extraction.remove_claims(self.store, [row["claim_id"] for row in obsolete
                if row["type"] in ("includes", "prerequisite")
                and (row["from_concept_id"], row["to_concept_id"], row["type"]) not in desired])
        for left, right, edge_type in prepared:
            claim = self.extraction.save_study_relation(self.notebook, right["chunkId"], left["id"], right["id"],
                {"type": edge_type, "note": "", "evidence": (left["evidenceId"], right["evidenceId"])})
            if claim:
                claims.add(claim)
        if complete or previous:
            for chunk in chunks:
                study_extraction.clear_obsolete(self.store, self.notebook, chunk["id"], contents, claims)
            study_extraction.structural_edges(self.store, self.notebook, revision, ())
        old_revision = self.data.get("replacesRevisionId")
        if old_revision and complete:
            self.extraction.detach_revision(self.notebook, old_revision)
        if complete or not previous:
            current_ids = {item["id"] for item in now.values()}
            for item in before.values():
                if item["id"] not in current_ids:
                    self.store.run("""UPDATE semantic_topic_links SET state='needs_review'
                                   WHERE state='accepted' AND (first_id=? OR second_id=?)""", item["id"], item["id"])
        self.store.run("""INSERT INTO semantic_sources VALUES (?,?,?) ON CONFLICT(source_id) DO UPDATE
                       SET revision_id=excluded.revision_id,nodes_json=excluded.nodes_json""",
                       source, revision, compact(decisions.prerequisite_order(now, edges)))
        touched_topics = set()
        for topic, local, other, label in candidates:
            first, second = sorted((now[local]["id"], other))
            if first != second and self.store.one("""SELECT 1 FROM semantic_sources ss
                    JOIN topic_sources ts ON ts.source_id=ss.source_id AND ts.topic_id=?
                    JOIN topics t ON t.id=ts.topic_id AND t.status='active'
                    JOIN sources s ON s.id=ss.source_id AND s.active_revision_id=ss.revision_id
                    JOIN topic_sources own ON own.topic_id=ts.topic_id AND own.source_id=?
                    JOIN json_each(ss.nodes_json) n ON json_extract(n.value,'$.id')=?
                    JOIN concepts c ON c.id=json_extract(n.value,'$.id') AND c.status='active'
                    WHERE c.notebook_id=? AND ss.source_id<>own.source_id""", topic, source, other, self.notebook):
                existing = self.store.one("""SELECT state FROM semantic_topic_links
                                           WHERE topic_id=? AND first_id=? AND second_id=?""", topic, first, second)
                if label == "different_idea" and existing and existing["state"] == "accepted":
                    self.store.run("""UPDATE semantic_topic_links SET state='needs_review'
                                   WHERE topic_id=? AND first_id=? AND second_id=?""", topic, first, second)
                else:
                    self.store.run("INSERT OR IGNORE INTO semantic_topic_links VALUES (?,?,?,?)",
                                   topic, first, second, "suggested" if label == "same_idea" else "different")
                    if label == "different_idea":
                        self.store.run("""UPDATE semantic_topic_links SET state='different'
                                       WHERE topic_id=? AND first_id=? AND second_id=? AND state IN ('suggested','dismissed')""",
                                       topic, first, second)
                touched_topics.add(topic)
        for topic in touched_topics:
            semantic_topics.reconcile(self.store, self.notebook, topic)
        self.store.run("""UPDATE concepts SET status='deleted',revision=revision+1
            WHERE notebook_id=? AND status='active' AND preferred_content_id IS NULL AND COALESCE(user_note,'')=''
            AND EXISTS (SELECT 1 FROM study_identity WHERE concept_id=concepts.id)
            AND NOT EXISTS (SELECT 1 FROM concept_contents WHERE concept_id=concepts.id)
            AND NOT EXISTS (SELECT 1 FROM concept_mentions WHERE concept_id=concepts.id)
            AND NOT EXISTS (SELECT 1 FROM relations WHERE from_concept_id=concepts.id OR to_concept_id=concepts.id)""",
            self.notebook)
        if now or before or complete:
            self.store.touch(self.notebook, True)
