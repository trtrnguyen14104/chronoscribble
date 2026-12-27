"""Local semantic records. No prompts, excerpts, credentials, or provider payloads."""
import json
import re
from typing import Literal, NotRequired, TypedDict

from . import decision_policy as policy, semantic_decisions as decisions
from .contracts import compact
from .sources import sha256


class EvidenceRef(TypedDict):
    """Half-open code point offsets within the run's normalized source revision."""
    chunkId: str
    start: int
    end: int


class ClaimCandidate(TypedDict):
    """Reference existing content fields or a directed relation for later verification."""
    targetId: str
    field: Literal["title", "summary", "markdown", "relation"]
    unitIds: list[str]
    origin: Literal["extracted", "inferred"]
    verificationStatus: Literal["unverified"]
    decisionId: NotRequired[str]


def provenance(data, row, models, units, embedded):
    engine = data["semanticEngine"]
    classifier = models.classifier() if engine == "jev" else row
    references: dict[str, EvidenceRef] = {
        u["id"]: {"chunkId": u["chunkId"], "start": u["start"], "end": u["end"]} for u in units
    }
    return {
        "policyVersion": policy.POLICY_VERSION, "revisionId": data["revisionId"], "runId": data["runId"],
        "engine": engine, "provider": classifier["preset"] or row["provider"], "model": classifier["model"],
        "writer": {"provider": row["preset"] or row["provider"], "model": row["model"]},
        "retrieval": "embedding" if embedded else "lexical", "units": references,
        **({"boundaryRuleThreshold": decisions.RULE_BOUNDARY if embedded else decisions.LEXICAL_BOUNDARY}
           if engine == "llm" else {}),
    }


class DecisionBatches:
    """Share a digest and originating job across the answers in one request."""
    def __init__(self, job_id):
        self.job_id = job_id
        self.entries = []
        self._restored = {}

    def record(self, state, questions, attempt):
        self.entries.append({"jobId": self.job_id, "requestHash": sha256(compact([state, questions])),
                             "attempt": attempt})
        return len(self.entries) - 1

    def restore(self, entries, index):
        """Copy each referenced batch once. The originating job survives retries."""
        if not isinstance(entries, list) or type(index) is not int or not 0 <= index < len(entries):
            return None
        if index in self._restored:
            return self._restored[index]
        entry = entries[index]
        if not isinstance(entry, dict):
            return None
        digest, attempt, job = entry.get("requestHash"), entry.get("attempt"), entry.get("jobId")
        if not (isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)
                and isinstance(job, str) and re.fullmatch("[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}", job)
                and type(attempt) is int and attempt in (1, 2)):
            return None
        self._restored[index] = len(self.entries)
        self.entries.append({"jobId": job, "requestHash": digest, "attempt": attempt})
        return self._restored[index]


def restored_answers(stored, context, batches):
    """Revalidate old and new records. Never resume on an unrecognized policy or source."""
    if stored.get("provenance", context) != context:
        return {}
    answers = stored.get("answers")
    if not isinstance(answers, dict):
        return {}
    safe = {}
    previous = stored.get("batches", [])
    engine = context["engine"]
    arity = {"content": 1, "identity": 2, "relation": 3}
    if engine == "jev":
        arity["boundary"] = 2
    for key, item in answers.items():
        task, *args = key.split(":")
        if not isinstance(item, dict) or len(args) != arity.get(task):
            continue
        if task == "relation" and args[-1] not in decisions.RELATION_KINDS:
            continue
        if any(unit not in context["units"] for unit in args[:2]):
            continue
        _, question = decisions.question(task, *args)
        raw = item.get("choice")
        if engine == "jev":
            raw = {"choice": raw, "probabilities": item.get("probabilities"),
                   "confidence": item.get("providerConfidence")}
        checked = policy.assess(engine, {key: raw}, key, question)
        if checked["status"] in policy.PROTOCOL_ERRORS or checked["status"] != item.get("status"):
            continue
        if any(k in item and item[k] != checked.get(k) for k in ("selectedProbability", "threshold")):
            continue
        if "batch" in item:
            index = batches.restore(previous, item["batch"])
            if index is None:
                continue
            checked["batch"] = index
        safe[key] = checked
    return safe


def published_trace(result):
    """Keep only the visible publication while a replacement is in flight."""
    semantic = result.get("semantic", {})
    fields = ("provenance", "fingerprint", "answers", "batches", "publication")
    if isinstance(semantic, dict) and all(key in semantic for key in fields):
        return {key: semantic[key] for key in fields}
    return result.get("publishedSemantic")


def preserve_publication(store, chunk):
    row = store.one("SELECT result_json FROM study_chunks WHERE chunk_id=?", chunk)
    prior = published_trace(json.loads(row[0])) if row else None
    return compact({"publishedSemantic": prior}) if prior else "{}"


def remove_topic_references(store, notebook, revision_ids):
    """A cross-document comparison can outlive the other source's own chunks."""
    rows = store.all("""SELECT sc.chunk_id,sc.result_json FROM study_chunks sc
        JOIN chunks k ON k.id=sc.chunk_id WHERE k.notebook_id=? AND k.chunk_index=0
        AND EXISTS (SELECT 1 FROM json_each(?) WHERE instr(sc.result_json,value)>0)""",
        notebook, compact(sorted(revision_ids)))
    for chunk_id, encoded in rows:
        result = json.loads(encoded)
        changed = False
        for name in ("semantic", "publishedSemantic"):
            publication = result.get(name, {}).get("publication", {})
            previous = publication.get("topicDecisions", [])
            retained = [item for item in previous if item["revisionId"] not in revision_ids]
            if len(previous) != len(retained):
                publication["topicDecisions"] = retained
                changed = True
        if changed:
            store.run("UPDATE study_chunks SET result_json=? WHERE chunk_id=?", compact(result), chunk_id)
