"""Persist a resolved semantic graph in the caller's publication transaction."""

import json

from . import semantic_graph, semantic_topics, study_extraction
from .contracts import compact, require
from .migrations import validate_semantic_nodes
from .semantic_contracts import ClaimCandidate
from .sources import sha256


def concept_snapshot(store, notebook, source):
    return {row["id"]: (row["revision"], row["names_json"]) for row in store.all("""
        SELECT c.id,c.revision,c.names_json
        FROM semantic_sources ss JOIN json_each(ss.nodes_json) node
        JOIN concepts c ON c.id=json_extract(node.value,'$.id') AND c.notebook_id=ss.notebook_id
        WHERE ss.notebook_id=? AND ss.source_id=? AND c.status='active'""", notebook, source)}


def reconcile_edits(store, notebook, source, snapshot):
    # Called under the publication BEGIN IMMEDIATE. Re-read only local state.
    # Never send manual names, notes or summaries to the writer.
    current = concept_snapshot(store, notebook, source)
    require(current.keys() == snapshot.keys(), 409, "ANALYSIS_RESTART_REQUIRED",
            "The source's concepts changed during analysis. Reanalyze the source.")
    for concept, (revision, names) in current.items():
        base_revision, base_names = snapshot[concept]
        if revision != base_revision:
            study_extraction.record_name_edits(store, notebook, concept, json.loads(base_names), json.loads(names))


def publish(extraction, notebook, data, chunks, definitions, notes, by_id, edges, language, previous, complete, candidates,
            *, source_drafts=False):
    store = extraction.store
    revision, source = data["revisionId"], data["sourceId"]
    before = json.loads(previous["nodes_json"]) if previous else {}
    chunk_by_id = {chunk["id"]: chunk for chunk in chunks}

    planned, by_new = semantic_graph.publication_plan(
        before, bool(previous and previous["revision_id"] == revision), definitions, by_id, notes)
    now, contents, claims = {}, set(), set()
    claim_candidates: list[ClaimCandidate] = []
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
        evidence = [study_extraction.save_quote(store, notebook, found_chunk, quote)
                    for found_chunk, quote in anchors]
        # Group summaries project child evidence without owning those ranges.
        identifier, content = study_extraction.save_node(store, notebook, chunk, node, language,
            1 if item["kind"] == "group" else 2, scope, citations=evidence, semantic=True)
        now[key] = {**item, "id": identifier, "scope": scope, "chunkId": chunk, "evidenceId": evidence[0]}
        contents.add(content)
        # Reference only the units actually visible to the writer. Source fallback uses one excerpt.
        visible = item["members"][:1 if source_drafts else semantic_graph.WRITER_MEMBER_LIMIT]
        for field in ("title", "summary", "markdown"):
            if written[field].strip():
                claim_candidates.append({"field": field, "targetId": content, "unitIds": visible,
                                         "origin": "extracted", "verificationStatus": "unverified"})
    prepared = semantic_graph.publication_edges(now, edges)
    if complete:
        desired = {(left["id"], right["id"], edge_type) for left, right, edge_type in prepared}
        obsolete = store.all("""SELECT sc.claim_id,r.from_concept_id,r.to_concept_id,
                     COALESCE(sr.type,sc.type) type
            FROM study_claims sc JOIN chunks k ON k.id=sc.chunk_id
            JOIN relation_claims c ON c.id=sc.claim_id JOIN relations r ON r.id=c.relation_id
            LEFT JOIN semantic_relations sr ON sr.claim_id=sc.claim_id
            WHERE k.notebook_id=? AND k.source_revision_id IN (?,?)""",
            notebook, revision, data.get("replacesRevisionId", revision))
        study_extraction.remove_claims(store, [row["claim_id"] for row in obsolete
            if row["type"] in ("includes", "prerequisite")
            and (row["from_concept_id"], row["to_concept_id"], row["type"]) not in desired])
    for left, right, edge_type in prepared:
        claim = extraction.save_study_relation(notebook, right["chunkId"], left["id"], right["id"],
            {"type": edge_type, "note": "", "evidence": (left["evidenceId"], right["evidenceId"])})
        if claim:
            claims.add(claim)
            # Endpoint citations are candidates for checking, never proof of the relation.
            pair = [left["members"][0], right["members"][0]]
            candidate: ClaimCandidate = {"field": "relation", "targetId": claim, "unitIds": pair,
                                         "origin": "inferred", "verificationStatus": "unverified"}
            if left["kind"] == right["kind"] == "idea":
                # The question uses source order, including reverse answers and part_of -> includes.
                a, b = sorted(pair, key=lambda key: by_id[key]["start"])
                kind = "part_of" if edge_type == "includes" else edge_type
                candidate["decisionId"] = f"relation:{a}:{b}:{kind}"
            claim_candidates.append(candidate)
    if complete or previous:
        for chunk in chunks:
            study_extraction.clear_obsolete(store, notebook, chunk["id"], contents, claims)
        study_extraction.structural_edges(store, notebook, revision, ())
    old_revision = data.get("replacesRevisionId")
    if old_revision and complete:
        extraction.detach_revision(notebook, old_revision)
    if complete or not previous:
        current_ids = {item["id"] for item in now.values()}
        for item in before.values():
            if item["id"] not in current_ids:
                store.run("""UPDATE semantic_topic_links SET state='needs_review'
                               WHERE notebook_id=? AND state='accepted' AND (first_id=? OR second_id=?)""",
                          notebook, item["id"], item["id"])
    store.run("""INSERT INTO semantic_sources(notebook_id,source_id,revision_id,nodes_json)
                   VALUES (?,?,?,?) ON CONFLICT(source_id) DO UPDATE
                   SET notebook_id=excluded.notebook_id,revision_id=excluded.revision_id,nodes_json=excluded.nodes_json""",
                   notebook, source, revision, compact(semantic_graph.prerequisite_order(now, edges)))
    validate_semantic_nodes(store.db, source)
    touched_topics = set()
    for topic, local, other, label in candidates:
        first, second = sorted((now[local]["id"], other))
        if first != second and store.one("""SELECT 1 FROM semantic_sources ss
                JOIN topic_sources ts ON ts.source_id=ss.source_id AND ts.topic_id=?
                JOIN topics t ON t.id=ts.topic_id AND t.status='active'
                JOIN sources s ON s.id=ss.source_id AND s.active_revision_id=ss.revision_id
                JOIN topic_sources own ON own.topic_id=ts.topic_id AND own.source_id=?
                JOIN json_each(ss.nodes_json) n ON json_extract(n.value,'$.id')=?
                JOIN concepts c ON c.id=json_extract(n.value,'$.id') AND c.status='active'
                WHERE c.notebook_id=? AND ss.source_id<>own.source_id""", topic, source, other, notebook):
            existing = store.one("""SELECT state FROM semantic_topic_links
                                       WHERE notebook_id=? AND topic_id=? AND first_id=? AND second_id=?""",
                                 notebook, topic, first, second)
            if label == "different_idea" and existing and existing["state"] == "accepted":
                store.run("""UPDATE semantic_topic_links SET state='needs_review'
                               WHERE notebook_id=? AND topic_id=? AND first_id=? AND second_id=?""",
                          notebook, topic, first, second)
            else:
                store.run("""INSERT INTO semantic_topic_links(notebook_id,topic_id,first_id,second_id,state)
                             VALUES (?,?,?,?,?) ON CONFLICT(topic_id,first_id,second_id) DO NOTHING""",
                          notebook, topic, first, second, "suggested" if label == "same_idea" else "different")
                if label == "different_idea":
                    store.run("""UPDATE semantic_topic_links SET state='different'
                                   WHERE notebook_id=? AND topic_id=? AND first_id=? AND second_id=?
                                   AND state IN ('suggested','dismissed')""", notebook, topic, first, second)
            touched_topics.add(topic)
    for topic in touched_topics:
        semantic_topics.reconcile(store, notebook, topic)
    store.run("""UPDATE concepts SET status='deleted',revision=revision+1
        WHERE notebook_id=? AND status='active' AND preferred_content_id IS NULL AND COALESCE(user_note,'')=''
        AND EXISTS (SELECT 1 FROM study_identity WHERE concept_id=concepts.id)
        AND NOT EXISTS (SELECT 1 FROM concept_name_edits WHERE concept_id=concepts.id)
        AND NOT EXISTS (SELECT 1 FROM concept_contents WHERE concept_id=concepts.id)
        AND NOT EXISTS (SELECT 1 FROM concept_mentions WHERE concept_id=concepts.id)
        AND NOT EXISTS (SELECT 1 FROM relations WHERE from_concept_id=concepts.id OR to_concept_id=concepts.id)""",
        notebook)
    if now or before or complete:
        store.touch(notebook, True)
    return claim_candidates
