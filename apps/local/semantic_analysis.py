"""Semantic analysis shares the source, candidates, validation and writer across engines."""
import asyncio
import json
import re
import unicodedata
from collections import defaultdict
from itertools import pairwise
from time import perf_counter

from . import decision_policy as policy, semantic_decisions as decisions, semantic_graph, semantic_units, study_extraction
from . import semantic_contracts
from .semantic_publication import concept_snapshot, publish, reconcile_edits
from .contracts import CONTRACTS, AppError, compact, read_contract, require, unique_keys
from .model_settings import checked_endpoint, compact_writer_supported
from .provider_transport import retry_delay
from .semantic_embeddings import cached_embeddings
from .sources import sha256


SCHEMAS = {task: read_contract(f"semantic-{task}.schema.json") for task in ("decisions", "writing")}
PROMPTS = {task: (CONTRACTS / "prompts" / f"semantic-{task}.txt").read_text(encoding="utf-8") + "\n" + compact(schema)
           for task, schema in SCHEMAS.items()}
MODEL_BATCH = 12
WRITING_BATCH = SCHEMAS["writing"]["properties"]["notes"]["maxItems"]
LOCAL_WRITING_BATCH = 6
WRITING_INPUT_CHARS = 16000
WRITING_TOKENS_PER_ID = 512
REPAIR_LIMIT = 6
REMOTE_PARALLELISM = 2
JEV_PARALLELISM = 3
DECISION_INPUT_BYTES = 30000
SEMANTIC_VERSION = 3
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
QUALIFIERS = (
    re.compile(r"\b(?:không|chẳng|chưa|never|not|no|cannot|without)\b|n['’]t\b"),
    re.compile(r"\b(?:nếu|trừ khi|chỉ khi|với điều kiện|if|unless|only when|provided that)\b"),
    re.compile(r"\b(?:có thể|có lẽ|may|might|possibly|perhaps)\b"),
)
DIRECTION = re.compile(r"\s+(causes?|requires?|gây ra|dẫn đến|đòi hỏi)\s+")


async def windows(items, width, send):
    """Bound outstanding work. Drain siblings before checkpointing or stopping."""
    for start in range(0, len(items), width):
        batch = items[start:start + width]
        results = await asyncio.gather(*(send(item) for item in batch), return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException) and not isinstance(result, AppError):
                raise result
            if isinstance(result, AppError) and result.status == 409:
                raise result
        yield list(zip(batch, results))


def fingerprint(data, row, models, units, pairs, scores, embedded, language):
    """Bind retry data to actual evidence, retrieval, policy and provider configuration."""
    templates = [decisions.question("content", "a"), decisions.question("boundary", "a", "b"),
                 decisions.question("identity", "a", "b")]
    templates.extend(decisions.question("relation", "a", "b", kind) for kind in decisions.RELATION_KINDS)
    return sha256(compact({
        "version": SEMANTIC_VERSION, "revision": data["revisionId"], "profile": row["revision"],
        "structure": [data.get("structureOptions"), data.get("structureVersion")],
        "engine": data["semanticEngine"], "writer": [row["provider"], row["model"], row["schema_support"]],
        "classifier": models.classifier() if data["semanticEngine"] == "jev" else None,
        "output": [data["outputLang"], language, models.output_tokens()],
        "prompts": PROMPTS, "templates": templates, "thresholds": policy.JEV_THRESHOLDS,
        "rules": [decisions.RULE_BOUNDARY, decisions.LEXICAL_BOUNDARY, semantic_units.OVERLAP,
                  semantic_units.BATCH_SIZE, MODEL_BATCH, DECISION_INPUT_BYTES],
        "units": sha256(compact(units)), "embedded": embedded,
        "pairs": sha256(compact([(a, b, scores.get((a, b))) for a, b in pairs])),
    }))


def writing_batches(subjects, output_tokens):
    limit = min(WRITING_BATCH, max(1, output_tokens // WRITING_TOKENS_PER_ID))
    batch, length = [], 2
    for subject in subjects:
        size = len(compact(subject))
        require(size + 2 <= WRITING_INPUT_CHARS, 422, "MODEL_REQUEST_REJECTED",
                "A single idea exceeds the writer input budget.")
        if batch and (len(batch) >= limit or length + size + 1 > WRITING_INPUT_CHARS):
            yield batch
            batch, length = [], 2
        length += size + bool(batch)
        batch.append(subject)
    if batch:
        yield batch


def copyable(subject):
    excerpts = subject["excerpts"]
    if subject["role"] != "idea" or len(excerpts) != 1 or "row" in excerpts[0]:
        return False
    text = excerpts[0]["text"]
    return 24 <= len(text) <= 240 and text.endswith((".", "!", "?")) and not re.search(r"[\[\]*_<>]", text)


def preserves_qualifiers(claim, excerpts, *, title=False):
    """Flag visible polarity and qualification changes. This is not an entailment test."""
    claim = unicodedata.normalize("NFC", claim).casefold().strip()
    if not claim or claim in excerpts:
        return True
    words = set(semantic_units.WORDS.findall(claim))
    if not words:
        return True
    matches = [(len(words.intersection(semantic_units.WORDS.findall(text))), text) for text in excerpts]
    overlap = max(count for count, _ in matches)
    # A short topic label need not state the proposition in its evidence.
    if title and (overlap < 3 or overlap < len(words) * 0.75):
        return True
    parts = DIRECTION.split(claim.rstrip(".!?"), maxsplit=1)
    for count, text in matches:
        if count != overlap:
            continue
        if len(parts) == 3 and parts[0] != parts[2] and (
                DIRECTION.split(text.rstrip(".!?"), maxsplit=1) == parts[::-1]):
            continue
        if all(bool(cue.search(text)) == bool(cue.search(claim)) for cue in QUALIFIERS):
            return True
    return False


def supported_note(subject, note):
    if not note["title"].strip() or note["summary"].strip() in ("", "="):
        return False
    source = "\n".join(value for excerpt in subject["excerpts"] for value in excerpt.values())
    written = "\n".join(note[key] for key in ("title", "summary", "markdown"))
    if "\x00" in written or not set(NUMBER.findall(written)) <= set(NUMBER.findall(source)):
        return False
    excerpts = [unicodedata.normalize("NFC", item["text"]).casefold().strip() for item in subject["excerpts"]]
    if not preserves_qualifiers(note["title"], excerpts, title=True):
        return False
    for field in ("summary", "markdown"):
        if unicodedata.normalize("NFC", note[field]).casefold().strip() in excerpts:
            continue
        for claim in re.split(r"(?<=[.!?])\s+|\n", note[field]):
            if not preserves_qualifiers(claim, excerpts):
                return False
    return True


def decision_batches(questions, make_state):
    """Bound serialized UTF-8 input, including shared context and all criteria."""
    if not questions:
        return
    payload = {"state": make_state(questions), "questions": questions}
    if len(compact(payload).encode()) <= DECISION_INPUT_BYTES:
        yield questions
    elif len(questions) == 1:
        raise AppError(422, "MODEL_REQUEST_REJECTED", "The decision exceeds the input budget.")
    else:
        items = list(questions.items())
        middle = len(items) // 2
        yield from decision_batches(dict(items[:middle]), make_state)
        yield from decision_batches(dict(items[middle:]), make_state)


async def resolve(engine, ask, make_state, questions, *, trace=None):
    """Retry protocol gaps once, retaining good answers if repair fails."""
    records = {}
    for attempt in (1, 2):
        state = make_state(questions)
        try:
            answers = await ask(state, questions)
        except AppError as error:
            if error.status == 409:
                raise
            if error.code != "MODEL_OUTPUT_INVALID":
                return records, error
            answers = dict.fromkeys(questions)
        batch = trace.record(state, questions, attempt) if trace is not None else None
        for key, question in questions.items():
            records[key] = policy.assess(engine, answers, key, question)
            if batch is not None:
                records[key]["batch"] = batch
        questions = {key: value for key, value in questions.items()
                     if records[key]["status"] in policy.PROTOCOL_ERRORS}
        if not questions:
            break
    return records, None


async def decide(units, pairs, scores, engine, ask, *, embedded, boundary_threshold=None, checkpoint=None,
                 fixed_boundaries=None, parallelism=1, progress=None, trace=None):
    """Resolve the same prepared candidate set with typed questions for either engine."""
    saved = {} if checkpoint is None else checkpoint[0]
    positions = {unit["id"]: i for i, unit in enumerate(units)}
    ids = list(positions)
    pair_ids = [(ids[i], ids[j]) for i, j in pairs]
    rank = {pair: scores.get(indices, 0) for pair, indices in zip(pair_ids, pairs)}
    boundaries = decisions.rule_boundaries(units, scores, embedded=embedded, threshold=boundary_threshold)
    errors = []
    failed_stages = []
    gaps = []

    async def collect(task, candidates):
        requested = [decisions.question(task, *item) for item in candidates]
        size = semantic_units.BATCH_SIZE if task == "content" or engine == "jev" else MODEL_BATCH

        def make_state(questions):
            return decisions.excerpt_state(units, positions, questions, boundaries)

        batches = []
        if not errors:
            for offset in range(0, len(requested), size):
                pending = {key: question for key, question in requested[offset:offset + size]
                           if policy.needs_retry(task, saved.get(key))}
                batches.extend(decision_batches(pending, make_state))

        async def send(questions):
            return await resolve(engine, ask, make_state, questions, trace=trace)

        completed = 0
        if progress and batches:
            progress(task, completed, len(batches))
        async for window in windows(batches, parallelism, send):
            for _, (records, error) in window:
                saved.update(records)
                if error:
                    errors.append(error.code)
                    failed_stages.append(task)
                    continue
                if any(item["status"] in policy.PROTOCOL_ERRORS for item in records.values()) and task not in gaps:
                    gaps.append(task)
                completed += 1
            if checkpoint:
                checkpoint[1](saved)
            if progress:
                progress(task, completed, len(batches))
            if errors:
                break
        records = {item: saved.get(key, {}) for item, (key, _) in zip(candidates, requested)}
        return ({item: policy.accepted(record) for item, record in records.items()},
                {item: policy.ranking_probability(record) for item, record in records.items()})

    if fixed_boundaries is not None:
        boundaries = fixed_boundaries
    elif engine == "jev":
        boundaries, _ = await collect("boundary", list(pairwise(ids)))
    content, _ = await collect("content", [(key,) for key in ids])
    labels = {key[0]: value for key, value in content.items()}
    eligible = [pair for pair in pair_ids if all(labels[key] == "content" for key in pair)]
    identity, identity_scores = await collect("identity", eligible)
    groups = semantic_graph.group_ideas(ids, labels, identity, rank, identity_scores)
    group_scores = semantic_graph.relation_candidates(groups, eligible, positions, rank)
    relation_answers, relation_scores = await collect("relation", [
        (a, b, kind) for a, b in sorted(group_scores) for kind in decisions.RELATION_KINDS])
    edges = semantic_graph.relationships(relation_answers, groups, group_scores, relation_scores)
    sections = semantic_graph.source_groups(units, groups, edges, boundaries) if "boundary" not in failed_stages else {}
    return {"groups": groups, "labels": labels, "boundaries": boundaries, "edges": edges, "sections": sections,
            "errors": errors, "failedStages": failed_stages, "gaps": gaps, "decisions": saved,
            "identity": identity, "relations": relation_answers}


class SemanticAnalysis:
    def __init__(self, extraction, job, data):
        self.extraction = extraction
        self.store = extraction.store
        self.job = job
        self.data = data
        self.engine = data["semanticEngine"]
        self.usage = {"requests": 0, "inputTokens": 0, "outputTokens": 0, "unreported": 0}
        self.notebook = job["notebook_id"]

    def current(self):
        return self.extraction.check_current(self.job, self.data)

    def heartbeat(self):
        row = self.current()
        self.store.run("UPDATE jobs SET lease_until=? WHERE id=?", self.extraction.lease(), self.job["id"])
        return row

    async def request(self, send, *args, **kwargs):
        retries = 0
        while True:
            row = self.heartbeat()
            try:
                return await send(row, *args, **kwargs, meter=self.usage)
            except AppError as error:
                delay = retry_delay(error, retries, row["timeout_seconds"])
                if delay is None:
                    raise
                retries += 1
                await asyncio.sleep(delay)

    async def model(self, task, payload):
        row = self.heartbeat()
        models = self.extraction.app.models
        target = checked_endpoint(row["base_url"], row["allow_insecure"])
        key = models.vault.unseal(row["api_key"]) if row["api_key"] else None
        schema = SCHEMAS[task] if row["schema_support"] == "supported" else None
        concise = task == "writing" and compact_writer_supported(row, target[0])
        try:
            raw = await self.request(models.compatible_chat, target, key, PROMPTS[task], compact(payload), schema,
                                     concise=concise)
        except AppError as error:
            if error.code != "MODEL_REQUEST_REJECTED" or (schema is None and not concise):
                raise
            raw = await self.request(models.compatible_chat, target, key, PROMPTS[task], compact(payload))
        try:
            value = json.loads(raw, object_pairs_hook=unique_keys)
        except (ValueError, RuntimeError, RecursionError) as error:
            raise AppError(502, "MODEL_OUTPUT_INVALID", "The semantic response was invalid.") from error
        require(self.extraction.app.contract.validator(SCHEMAS[task]).is_valid(value), 502,
                "MODEL_OUTPUT_INVALID", "The semantic response had an invalid shape.")
        return value

    async def ask(self, state, questions):
        if self.engine == "jev":
            return await self.request(self.extraction.app.models.classifier_answers, {
                "state": state, "questions": questions,
            })
        raw = await self.model("decisions", {"task": "semantic_decisions", "state": state, "questions": questions})
        answers = defaultdict(list)
        for item in raw["answers"]:
            answers[item["id"]].append(item["choice"])
        return {identifier: values[0] if len(values) == 1 else None for identifier, values in answers.items()}

    async def write(self, subjects, language, saved, checkpoint, *, parallelism=1, progress=None, batch_limit=WRITING_BATCH):
        limit = min(self.extraction.app.models.output_tokens(), batch_limit * WRITING_TOKENS_PER_ID)
        pending = [{**subject, "copySummary": True} if self.data.get("outputLang") == "auto" and copyable(subject)
                   else subject for subject in subjects if subject["id"] not in saved]
        budget_error = None
        try:
            batches = list(writing_batches(pending, limit))
        except AppError as error:
            # Do not lose independent notes when a single idea cannot fit.
            budget_error = error.code
            pending = [subject for subject in pending if len(compact([subject])) <= WRITING_INPUT_CHARS]
            batches = list(writing_batches(pending, limit))

        async def send(batch):
            return await self.model("writing", {"task": "semantic_write", "outputLang": language, "ideas": batch})

        if progress:
            progress("writing", len(saved), len(subjects))
        # One additional request per run, only for absent or rejected IDs.
        for attempt in range(2):
            async for window in windows(batches, parallelism, send):
                error = None
                for batch, result in window:
                    if isinstance(result, AppError):
                        if result.code == "MODEL_QUOTA" or not error:
                            error = result.code
                        continue
                    by_id = defaultdict(list)
                    for note in result["notes"]:
                        by_id[note["id"]].append(note)
                    for subject in batch:
                        key = subject["id"]
                        notes = by_id[key]
                        if len(notes) != 1:
                            continue
                        note = notes[0]
                        if subject.get("copySummary"):
                            note = {**note, "summary": subject["excerpts"][0]["text"], "markdown": ""}
                        if supported_note(subject, note):
                            saved[key] = note
                checkpoint(saved)
                if progress:
                    progress("writing", len(saved), len(subjects))
                if error:
                    return error
            missing = [item for item in pending if item["id"] not in saved]
            if not missing:
                return budget_error
            if attempt == 0:
                batches = [next(writing_batches(missing[:REPAIR_LIMIT], limit))]
        return "COVERAGE_INCOMPLETE"

    async def run(self, text, chunks):
        started = perf_counter()
        snapshot = concept_snapshot(self.store, self.notebook, self.data["sourceId"])
        outline, blocked = None, False
        if "structureOptions" in self.data:
            sections, tables = study_extraction.structure(text)
            outline = await self.extraction.recover_outline(
                self.job, self.data, text, chunks, sections, tables,
                lambda payload: self.request(self.extraction.app.models.classifier_answers, payload))
            blocked = (bool(outline["errors"]) and not any(section["group"] for section in sections)
                       and bool(self.data.get("replace") or self.data.get("replacesRevisionId")))
        units = semantic_units.source_units(text, chunks, outline=outline)
        root = self.store.root / "models" / "multilingual-e5-small"
        embeddings = await cached_embeddings(self.store, units, [self.data["revisionId"]] * len(units),
                                             root, self.heartbeat)
        pairs, scores = await asyncio.to_thread(semantic_units.candidates, units, embeddings)
        row = self.current()
        local = checked_endpoint(row["base_url"], row["allow_insecure"])[1]
        parallelism = 1 if local else REMOTE_PARALLELISM

        def progress(stage, done, total):
            self.extraction.set_progress(self.job["id"], "semantic_" + stage, done, total)

        first = json.loads(chunks[0]["result_json"])
        language = self.extraction.analysis_language(self.data["outputLang"], text)
        signature = fingerprint(self.data, row, self.extraction.app.models, units, pairs, scores,
                                embeddings is not None, language)
        context = semantic_contracts.provenance(self.data, row, self.extraction.app.models, units, embeddings is not None)
        stored = first.get("semantic", {})
        if stored.get("fingerprint") != signature or stored.get("provenance", context) != context:
            stored = {}
        trace = semantic_contracts.DecisionBatches(self.job["id"])
        saved = semantic_contracts.restored_answers(stored, context, trace)
        rendered = stored.get("notes", {})
        semantic = {"fingerprint": signature, "answers": saved, "batches": trace.entries,
                    "notes": rendered, "provenance": context}
        first_id = chunks[0]["id"]

        def checkpoint():
            self.current()
            # A retry may replace a partial checkpoint before the new graph commits.
            self.store.run("""UPDATE study_chunks SET result_json=json_set(
                CASE WHEN json_type(result_json,'$.semantic.publication')='object'
                THEN json_set(result_json,'$.publishedSemantic',json_remove(result_json->'$.semantic','$.notes'))
                ELSE result_json END,'$.semantic',json(?)) WHERE chunk_id=?""", compact(semantic), first_id)

        prepared = perf_counter()
        analysis = await decide(units, pairs, scores, self.engine, self.ask, embedded=embeddings is not None,
                                checkpoint=(saved, lambda _: checkpoint()), progress=progress, trace=trace,
                                parallelism=JEV_PARALLELISM if self.engine == "jev" else parallelism)
        by_id = {unit["id"]: unit for unit in units}
        definitions, edges, subjects = semantic_graph.draft_plan(analysis, by_id)
        # A retry can change membership after unresolved judgments have been answered.
        hashes = {item["id"]: sha256(compact([definitions[item["id"]], item])) for item in subjects}
        by_leader = {}
        for subject in subjects:
            key = subject["id"]
            note = rendered.get(hashes[key])
            if note and note["id"] == key and supported_note(subject, note):
                by_leader[key] = note

        def checkpoint_notes(notes):
            rendered.update({hashes[key]: value for key, value in notes.items()})
            checkpoint()

        planned = perf_counter()
        # A Jev decision quota and the primary writer quota are independent.
        error = None
        if self.engine == "jev" or not analysis["errors"]:
            batch_limit = LOCAL_WRITING_BATCH if local else WRITING_BATCH
            if first.get("code") == "MODEL_OUTPUT_TRUNCATED":
                batch_limit = 4
            error = await self.write(subjects, language, by_leader, checkpoint_notes,
                                     parallelism=parallelism, progress=progress,
                                     batch_limit=batch_limit)
        written = perf_counter()
        self.timings = {"prepareMs": round((prepared - started) * 1000),
                        "decideMs": round((planned - prepared) * 1000),
                        "writeMs": round((written - planned) * 1000)}
        for parent, children in analysis["sections"].items():
            if not any(child in by_leader for child in children):
                by_leader.pop(parent, None)
        missing = {key for key, label in analysis["labels"].items() if label == "uncertain"}
        missing.update(key for leader, definition in definitions.items()
                       if definition["kind"] == "idea" and leader not in by_leader for key in definition["members"])
        complete = not (blocked or missing or analysis["errors"] or analysis["gaps"] or error
                        or len(by_leader) != len(definitions))
        pending = [unit for unit in units if unit["id"] in missing]
        topic_records = []
        candidates = []
        if complete:
            candidates = await self.topic_candidates(analysis["groups"], by_id, by_leader, root, topic_records, trace)
        # A failed first write can still show exact excerpts. Keep them out of
        # the accepted-note checkpoint so retry will request real titles again.
        drafts = False
        if error and not by_leader and self.data["outputLang"] == "auto" and not (
                self.data.get("replace") or self.data.get("replacesRevisionId")):
            for key, members in analysis["groups"].items():
                excerpt = by_id[members[0]]["text"]
                by_leader[key] = {"title": study_extraction.shorten(excerpt, 100), "summary": excerpt, "markdown": ""}
            drafts = bool(by_leader)
        with self.store.transaction():
            self.current()
            previous = self.store.one("SELECT * FROM semantic_sources WHERE source_id=?", self.data["sourceId"])
            if complete or (not self.data.get("replace") and not self.data.get("replacesRevisionId")):
                reconcile_edits(self.store, self.notebook, self.data["sourceId"], snapshot)
                claims = publish(self.extraction, self.notebook, self.data, chunks, definitions, by_leader, by_id,
                                 edges, language, previous, complete, candidates, source_drafts=drafts)
                if topic_records:
                    # Another source can be deleted or replaced while its comparison is in flight.
                    active = {r[0] for r in self.store.all(
                        "SELECT active_revision_id FROM sources WHERE notebook_id=? AND status='ready'", self.notebook)}
                    topic_records = [record for record in topic_records if record["revisionId"] in active]
                publication = {"jobId": self.job["id"], "complete": complete, "sourceDrafts": drafts,
                               "claimCandidates": claims, "topicDecisions": topic_records}
                if self.engine == "llm":
                    publication["ruleBoundaries"] = {f"boundary:{a}:{b}": value
                                                     for (a, b), value in analysis["boundaries"].items()}
                semantic["publication"] = publication
                self.store.run("""UPDATE study_chunks SET result_json=json_set(
                    json_remove(result_json,'$.publishedSemantic'),'$.semantic',json(?)) WHERE chunk_id=?""",
                    compact(semantic), first_id)
            failures = list(zip(analysis["failedStages"], analysis["errors"]))
            failures.extend((task, "MODEL_OUTPUT_INVALID") for task in analysis["gaps"])
            if error:
                failures.append(("writing", error))
            if blocked and not failures:
                failures.append((None, outline["errors"][0]))
            stage, code = next((pair for pair in failures if pair[1] == "MODEL_QUOTA"),
                               failures[0] if failures else (None, "COVERAGE_INCOMPLETE"))
            self.finish(chunks, pending, complete, code, embeddings is not None, stage, drafts, outline)

    def finish(self, chunks, pending, complete, code, embedded, stage=None, drafts=False, outline=None):
        pending_by_chunk = defaultdict(list)
        for unit in pending:
            pending_by_chunk[unit["chunkId"]].append(unit)
        for chunk in chunks:
            if complete:
                self.store.run("""UPDATE study_chunks SET state='complete',
                    result_json=json_remove(result_json,'$.semantic.notes','$.code','$.unclassified','$.sourceDrafts')
                    WHERE chunk_id=?""", chunk["id"])
            else:
                excerpts = [{"start": unit["start"] - chunk["source_start"],
                             "end": unit["end"] - chunk["source_start"], "text": unit["text"],
                             "context": unit["context"]}
                            for unit in pending_by_chunk[chunk["id"]]]
                self.store.run("""UPDATE study_chunks SET state='partial',result_json=
                               json_set(result_json,'$.code',?,'$.unclassified',json(?),'$.sourceDrafts',json(?))
                               WHERE chunk_id=?""",
                               code, compact(excerpts), compact("semantic" if drafts else False), chunk["id"])
        result = {"kind": "studyAnalysis", "complete": complete, "semanticEngine": self.engine,
                  "semanticCandidates": "embedding" if embedded else "lexical", "timings": self.timings,
                  "usage": self.usage}
        if outline and outline["errors"]:
            result["structureWarnings"] = outline["errors"]
        if stage:
            result["interruptedStage"] = stage
        self.extraction.sources.finish_job(self.job["id"], result, total=len(chunks))
        self.extraction.set_progress(self.job["id"], "complete", len(chunks) if complete else 0, len(chunks))

    def topic_pages(self):
        cursor = ("", "")
        while True:
            rows = self.store.all("""SELECT a.topic_id,b.source_id,ss.revision_id,ss.nodes_json,t.text
                FROM topic_sources a JOIN topics p ON p.id=a.topic_id AND p.status='active'
                JOIN topic_sources b ON b.topic_id=a.topic_id AND a.source_id<>b.source_id
                JOIN semantic_sources ss ON ss.source_id=b.source_id
                JOIN sources s ON s.id=b.source_id AND s.status='ready' AND s.active_revision_id=ss.revision_id
                JOIN source_texts t ON t.revision_id=ss.revision_id
                WHERE a.notebook_id=? AND a.source_id=? AND (a.topic_id,b.source_id)>(?,?)
                ORDER BY a.topic_id,b.source_id LIMIT 64""", self.notebook, self.data["sourceId"], *cursor)
            if not rows:
                return
            cursor = rows[-1]["topic_id"], rows[-1]["source_id"]
            pooled = defaultdict(dict)
            for row in rows:
                for item in json.loads(row["nodes_json"]).values():
                    if item["kind"] != "idea":
                        continue
                    start, end = item["ranges"][0]
                    pooled[row["topic_id"]][item["id"]] = {
                        "id": item["id"], "text": row["text"][start:end], "context": "",
                        "revisionId": row["revision_id"], "start": start, "end": end}
            yield from pooled.items()
            if len(rows) < 64:
                return

    async def topic_candidates(self, groups, by_id, notes, root, topic_records, trace):
        current = [{**by_id[key], "context": notes[key]["title"]} for key in groups if key in notes]
        candidates = []
        if not current:
            return candidates
        for topic, existing in self.topic_pages():
            self.heartbeat()
            excerpts = [*current, *existing.values()]
            revisions = [self.data["revisionId"]] * len(current) + [item["revisionId"] for item in existing.values()]
            embeddings = await cached_embeddings(self.store, excerpts, revisions, root, self.heartbeat)
            between = await asyncio.to_thread(semantic_units.cross_document_pairs, excerpts, len(current), embeddings)
            positions = {item["id"]: index for index, item in enumerate(excerpts)}

            def make_state(questions):
                indexes = {positions[key] for label in questions for key in label.split(":")[1:]}
                return {"excerpts": [{field: excerpts[index][field] for field in ("id", "text", "context", "row")
                                      if field in excerpts[index]} for index in sorted(indexes)]}

            for offset in range(0, len(between), MODEL_BATCH):
                batch = between[offset:offset + MODEL_BATCH]
                questions = dict(decisions.question("identity", excerpts[a]["id"], excerpts[b]["id"]) for a, b in batch)
                for subset in decision_batches(questions, make_state):
                    records, error = await resolve(self.engine, self.ask, make_state, subset, trace=trace)
                    for key, answer in records.items():
                        other = existing[key.split(":")[2]]
                        topic_records.append({"topicId": topic, "decisionId": key, "answer": answer,
                                              "revisionId": other["revisionId"], "start": other["start"],
                                              "end": other["end"]})
                    candidates.extend((topic, *key.split(":")[1:], policy.accepted(record))
                                      for key, record in records.items() if record["status"] == "accepted")
                    if error:
                        return candidates
        return candidates
