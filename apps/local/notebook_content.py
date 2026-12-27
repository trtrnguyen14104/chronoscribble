import json
import sqlite3
import unicodedata
from collections import defaultdict

from .contracts import Reply, compact, match_revision, new_id, require, stamp
from .graph import concept_hierarchy, project, resolve_concept
from . import semantic_topics, study_extraction

SEARCH_SOURCES = """
    SELECT s.rowid AS row_id,s.id,s.title,COALESCE(t.text,'') text
    FROM sources s LEFT JOIN source_texts t ON t.revision_id=s.active_revision_id
    WHERE s.notebook_id=? AND s.status<>'deleted'
"""
SOURCE_ORDER = " ORDER BY s.added_at DESC,s.id"


def search_key(text):
    return "".join(
        character for character in unicodedata.normalize("NFD", text)
        if not unicodedata.category(character).startswith("M")
    ).replace("đ", "d").replace("Đ", "D").lower()


def identity_key(text):
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


class NotebookContent:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        self.source_index = None
        self.fts_unavailable = None
        self.handlers = {
            "listTopics": self.list_topics,
            "getTopic": lambda _, p, __: self.topic(p["notebookId"], p["topicId"]),
            "createTopic": lambda _, p, body: Reply(self.set_topic(p["notebookId"], body, new_id()), 201),
            "updateTopic": self.update_topic,
            "deleteTopic": self.delete_topic,
            "listConcepts": self.list_concepts,
            "getConcept": self.get_concept,
            "createUserConcept": self.create_concept,
            "updateConcept": self.update_concept,
            "searchNotebook": self.search,
            "getEvidenceLocation": self.evidence_location,
            "lookupSourceConcept": self.lookup,
            "getKnowledgeTree": self.tree,
            "getKnowledgeGraph": self.graph,
            "listRelations": self.list_relations,
            "getGraphRelation": self.get_graph_relation,
            "reviewSemanticGroup": self.review_semantic_group,
            "listKnowledgeChanges": self.history,
        }

    def list_topics(self, request, p, _):
        notebook = p["notebookId"]
        rows = self.store.all("SELECT id FROM topics WHERE notebook_id=? AND status='active' ORDER BY name,id", notebook)
        return self.app.page([self.topic(notebook, row["id"]) for row in rows], request)

    def topic(self, notebook, topic_id):
        row = self.store.one("SELECT * FROM topics WHERE notebook_id=? AND id=? AND status='active'", notebook, topic_id)
        require(row, 404, "NOT_FOUND", "Topic not found.")
        value = {
            "id": row["id"], "notebookId": notebook, "name": row["name"],
            **({"parentId": row["parent_id"]} if row["parent_id"] else {}),
            "sourceIds": [r[0] for r in self.store.all("SELECT source_id FROM topic_sources WHERE topic_id=? ORDER BY source_id",
                                                      topic_id)],
            "conceptIds": [r[0] for r in self.store.all("SELECT concept_id FROM topic_concepts WHERE topic_id=? ORDER BY concept_id",
                                                       topic_id)],
            "revision": row["revision"], "status": row["status"],
        }
        return value

    def set_topic(self, notebook, data, topic_id):
        parent = data.get("parentId")
        seen = {topic_id}
        while parent:
            require(parent not in seen, 422, "INVALID_GRAPH", "A topic cannot contain a cycle.")
            seen.add(parent)
            parent = self.topic(notebook, parent).get("parentId")
        sources, concepts = data["sourceIds"], data["conceptIds"]
        for identifier in sources:
            require(self.store.one("SELECT 1 FROM sources WHERE notebook_id=? AND id=? AND status<>'deleted'",
                                   notebook, identifier), 404, "NOT_FOUND", "Source not found.")
        for identifier in concepts:
            require(self.store.one("SELECT 1 FROM concepts WHERE notebook_id=? AND id=? AND status='active'",
                                   notebook, identifier), 404, "NOT_FOUND", "Concept not found.")
        self.store.run(
            "INSERT INTO topics VALUES (?,?,?,?,'active',1) ON CONFLICT(id) DO UPDATE "
            "SET name=excluded.name,parent_id=excluded.parent_id,revision=topics.revision+1",
            topic_id, notebook, data["name"].strip(), data.get("parentId"),
        )
        self.store.run("DELETE FROM topic_sources WHERE topic_id=?", topic_id)
        self.store.run("DELETE FROM topic_concepts WHERE topic_id=?", topic_id)
        self.store.db.executemany("INSERT INTO topic_sources VALUES (?,?,?)",
                                  ((notebook, topic_id, identifier) for identifier in sources))
        self.store.db.executemany("INSERT INTO topic_concepts VALUES (?,?,?)",
                                  ((notebook, topic_id, identifier) for identifier in concepts))
        self.store.touch(notebook, True)
        return self.topic(notebook, topic_id)

    def update_topic(self, request, p, body):
        topic = self.topic(p["notebookId"], p["topicId"])
        match_revision(request.headers.get("If-Match"), topic["revision"])
        return self.set_topic(p["notebookId"], {**topic, **body}, p["topicId"])

    def delete_topic(self, request, p, _):
        notebook, topic_id = p["notebookId"], p["topicId"]
        match_revision(request.headers.get("If-Match"), self.topic(notebook, topic_id)["revision"])
        self.store.run("UPDATE topics SET parent_id=NULL,revision=revision+1 WHERE notebook_id=? AND parent_id=?",
                       notebook, topic_id)
        self.store.run("DELETE FROM topic_sources WHERE topic_id=?", topic_id)
        self.store.run("DELETE FROM topic_concepts WHERE topic_id=?", topic_id)
        self.store.run("UPDATE topics SET status='deleted',revision=revision+1 WHERE id=?", topic_id)
        self.store.run(
            "UPDATE diagrams SET status='missing_dependency',revision=revision+1 WHERE notebook_id=? "
            "AND json_extract(scope_json,'$.kind')='topic' AND json_extract(scope_json,'$.topicId')=? "
            "AND status<>'redacted'", notebook, topic_id,
        )
        self.store.touch(notebook, True)
        return Reply(status=204)

    @staticmethod
    def review_fields(row):
        return {"reviewer": row["reviewer"], "reviewedAt": row["reviewed_at"]} if row["reviewer"] else {}

    def evidence_fields(self, row, *, relation=False):
        table, field = (("relation_claim_evidence", "claim_id") if relation
                        else ("concept_content_evidence", "content_id"))
        citations = self.store.all(f"""
            SELECT ce.evidence_id, s.active_revision_id IS NOT k.source_revision_id superseded,
                   s.status<>'ready' unavailable
            FROM {table} ce JOIN evidence e ON e.id=ce.evidence_id
            JOIN chunks k ON k.id=e.chunk_id JOIN source_revisions r ON r.id=k.source_revision_id
            JOIN sources s ON s.id=r.source_id WHERE ce.{field}=? ORDER BY ce.evidence_id""", row["id"])
        lifecycle = "active"
        if any(c["superseded"] for c in citations):
            lifecycle = "superseded"
        elif any(c["unavailable"] for c in citations) or (not citations and row["origin"] != "user"):
            lifecycle = "unavailable"
        # A quote match, classifier vote or human approval is not a verifier result.
        return {"evidenceIds": [c["evidence_id"] for c in citations], "origin": row["origin"],
                "verificationStatus": "unverified", "lifecycleStatus": lifecycle,
                "reviewStatus": row["review_status"], **self.review_fields(row)}

    def concept(self, notebook, concept_id):
        row = self.store.one("SELECT * FROM concepts WHERE notebook_id=? AND id=? AND status='active'",
                             notebook, concept_id)
        require(row, 404, "NOT_FOUND", "Concept not found.")
        aliases = []
        for alias in self.store.all("SELECT * FROM concept_aliases WHERE notebook_id=? AND concept_id=? ORDER BY id",
                                    notebook, concept_id):
            aliases.append({"text": alias["text"], **({"lang": alias["lang"]} if alias["lang"] else {}),
                            "origin": alias["origin"], "accepted": bool(alias["accepted"])})
        contents = []
        for content in self.store.all("""SELECT cc.*,sc.kind,sc.level,sc.markdown FROM concept_contents cc
                                      LEFT JOIN study_content sc ON sc.content_id=cc.id
                                      WHERE cc.notebook_id=? AND cc.concept_id=?
                                      ORDER BY cc.id<>?,cc.origin<>'user',cc.id""",
                                      notebook, concept_id, row["preferred_content_id"] or "",
                                      ):
            fields = self.evidence_fields(content)
            stale = (content["origin"] == "extracted" and content["review_status"] == "accepted"
                     and fields["lifecycleStatus"] != "active")
            contents.append({
                "id": content["id"], "lang": content["lang"], "name": content["name"], "summary": content["summary"],
                "contentStatus": content["content_status"], **fields,
                **({"study": {"kind": content["kind"], "level": content["level"], "markdown": content["markdown"]}}
                   if content["kind"] is not None else {}),
                **({"needsSourceReview": True} if stale else {}),
            })
        return {
            "id": row["id"], "notebookId": notebook, "names": json.loads(row["names_json"]),
            "aliases": aliases, "contents": contents,
            **({"preferredContentId": row["preferred_content_id"]} if row["preferred_content_id"] else {}),
            "contentStatus": row["content_status"], "userNote": row["user_note"] or "",
            "revision": row["revision"], "status": row["status"],
            "suggestedSourceIds": [r[0] for r in self.store.all(
                "SELECT source_id FROM concept_suggested_sources WHERE concept_id=? ORDER BY source_id", concept_id,
            )],
            "mentionEvidenceIds": [r[0] for r in self.store.all(
                "SELECT evidence_id FROM concept_mentions WHERE concept_id=? ORDER BY evidence_id", concept_id,
            )],
            "possibleDuplicateIds": [r[0] for r in self.store.all("""
                SELECT DISTINCT c.id FROM study_identity ours JOIN study_identity other
                  ON other.fingerprint=ours.fingerprint
                JOIN concepts c ON c.id=other.concept_id
                WHERE ours.concept_id=? AND ours.fingerprint GLOB 'name:*'
                  AND c.notebook_id=? AND c.id<>? AND c.status='active' ORDER BY c.id LIMIT 25
            """, concept_id, notebook, concept_id)],
        }

    def get_concept(self, _, p, __):
        notebook = p["notebookId"]
        return self.concept(notebook, resolve_concept(self.store, notebook, p["conceptId"]))

    def list_concepts(self, request, p, _):
        notebook = p["notebookId"]
        rows = self.store.all("SELECT id FROM concepts WHERE notebook_id=? AND status='active' ORDER BY id", notebook)
        return self.app.page([self.concept(notebook, row["id"]) for row in rows], request,
                             graphRevision=self.store.notebook(notebook)["graphRevision"])

    def create_concept(self, _, p, data):
        notebook, concept_id = p["notebookId"], new_id()
        self.store.run("INSERT INTO concepts VALUES (?,?,?,'mentioned_only','active',NULL,NULL,?,1)",
                       concept_id, notebook, compact(data["names"]), data["userNote"])
        study_extraction.record_name_edits(self.store, notebook, concept_id, {}, data["names"])
        if "mention" in data:
            mention = data["mention"]
            chunk = self.store.one("SELECT text FROM chunks WHERE id=? AND notebook_id=?", mention["chunkId"], notebook)
            start, end = int(mention["start"]), int(mention["end"])
            require(chunk and start < end <= len(chunk[0]), 422,
                    "EVIDENCE_MISMATCH", "The selected text is outside the source chunk.")
            evidence = new_id()
            self.store.run("INSERT INTO evidence VALUES (?,?,?,?,?,?,'exact','pending',NULL,NULL,1)",
                           evidence, notebook, mention["chunkId"], start, end, chunk[0][start:end])
            self.store.run("INSERT INTO concept_mentions VALUES (?,?,?)", notebook, concept_id, evidence)
        self.store.touch(notebook, True)
        return Reply(self.concept(notebook, concept_id), 201)

    def update_concept(self, request, p, data):
        notebook, concept_id = p["notebookId"], p["conceptId"]
        before = self.concept(notebook, concept_id)
        match_revision(request.headers.get("If-Match"), before["revision"])
        require("aliases" not in data and not data.get("preferredContentId"), 422, "UNSUPPORTED_IN_PHASE",
                "Content review and aliases are not available in this milestone.")
        source_ids = data.get("suggestedSourceIds")
        for source in source_ids or []:
            require(self.store.one("SELECT 1 FROM sources WHERE notebook_id=? AND id=? AND status<>'deleted'", notebook, source),
                    404, "NOT_FOUND", "Source not found.")
        names = data.get("names", before["names"])
        study_extraction.record_name_edits(self.store, notebook, concept_id, before["names"], names)
        self.store.run("UPDATE concepts SET names_json=?,user_note=?,revision=revision+1 WHERE id=? AND notebook_id=?",
                       compact(names), data.get("userNote", before["userNote"]),
                       concept_id, notebook)
        if "summary" in data:
            lang = data.get("summaryLang") or next(iter(names), "vi")
            name = names.get(lang) or next(iter(names.values()))
            summary = data["summary"].strip()
            require(summary, 422, "INVALID_REQUEST", "Enter a summary before saving.")
            previous = next((item for item in before["contents"] if item["lang"] == lang), None)
            if previous and previous["origin"] == "user":
                content = previous["id"]
                self.store.run("UPDATE concept_contents SET name=?,summary=?,reviewed_at=? WHERE id=?",
                               name, summary, stamp(), content)
            else:
                content = new_id()
                self.store.run("INSERT INTO concept_contents VALUES (?,?,?,?,?,?,'explained','user','accepted','local_owner',?)",
                               content, notebook, concept_id, lang, name, summary, stamp())
                if previous and "study" in previous:
                    study = previous["study"]
                    self.store.run("INSERT INTO study_content VALUES (?,?,?,'')",
                                   content, study["kind"], study["level"])
            self.store.run("UPDATE concepts SET preferred_content_id=?,content_status='explained' WHERE id=?",
                           content, concept_id)
        if source_ids is not None:
            self.store.run("DELETE FROM concept_suggested_sources WHERE concept_id=?", concept_id)
            self.store.db.executemany("INSERT INTO concept_suggested_sources VALUES (?,?,?)",
                                      ((notebook, concept_id, source) for source in source_ids))
        self.store.touch(notebook, True)
        return self.concept(notebook, concept_id)

    def accepted_aliases(self, notebook):
        aliases = defaultdict(list)
        for row in self.store.all("SELECT concept_id,text FROM concept_aliases WHERE notebook_id=? AND accepted=1",
                                  notebook):
            aliases[row["concept_id"]].append(row["text"])
        return aliases

    def clear_source_index(self, notebook):
        if self.source_index and self.source_index[:2] == (self.store.db, notebook):
            self.store.run("DROP TABLE temp.source_search")
            self.source_index = None

    def source_hits(self, notebook, revision, term):
        db = self.store.db
        scope = (db, notebook, revision)
        if db is not self.fts_unavailable and self.source_index != scope:
            # Keep one notebook's derived projection in memory rather than in the portable workspace.
            if self.store.one("PRAGMA temp_store")[0] != 2:
                self.store.run("PRAGMA temp_store=MEMORY")
            try:
                with self.store.transaction():
                    self.store.run("DROP TABLE IF EXISTS temp.source_search")
                    self.store.run("CREATE VIRTUAL TABLE temp.source_search USING fts5("
                                   "folded, tokenize='trigram case_sensitive 1')")
                    db.executemany("INSERT INTO temp.source_search(rowid,folded) VALUES (?,?)", (
                        (row["row_id"], search_key(f"{row['title']}\n{row['text']}"))
                        for row in db.execute(SEARCH_SOURCES, (notebook,))
                    ))
                self.source_index = scope
            except sqlite3.OperationalError as error:
                if str(error) not in ("no such module: fts5", "no such tokenizer: trigram"):
                    raise
                self.fts_unavailable = db
        if db is self.fts_unavailable:
            return [row for row in self.store.all(SEARCH_SOURCES + SOURCE_ORDER, notebook)
                    if term in search_key(f"{row['title']}\n{row['text']}")]

        if len(term) >= 3 and "\0" not in term:
            condition, value = "folded MATCH ?", '"' + term.replace('"', '""') + '"'
        else:
            condition, value = "instr(folded,?)>0", term
        return self.store.all(SEARCH_SOURCES + f" AND s.rowid IN (SELECT rowid FROM temp.source_search WHERE {condition})"
                              + SOURCE_ORDER, notebook, value)

    def search(self, request, p, _):
        notebook = p["notebookId"]
        revision = self.store.notebook(notebook)["graphRevision"]
        term = search_key(request.query["q"])
        entity = request.query.get("entityType")
        queries = {
            "topic": "SELECT id,name title,'' text FROM topics WHERE notebook_id=? AND status='active' ORDER BY name,id",
            "concept": """SELECT id,names_json title,COALESCE(user_note,'') text FROM concepts
                WHERE notebook_id=? AND status='active' ORDER BY id""",
        }
        matches = []
        if entity in (None, "source"):
            matches.extend({"id": row["id"], "entityType": "source", "title": row["title"],
                            "snippet": row["text"][:240], "indexGraphRevision": revision}
                           for row in self.source_hits(notebook, revision, term))
        for kind, query in queries.items():
            if entity and entity != kind:
                continue
            aliases = self.accepted_aliases(notebook) if kind == "concept" else {}
            for row in self.store.all(query, notebook):
                title = " / ".join(json.loads(row["title"]).values()) if kind == "concept" else row["title"]
                if (term in search_key(f"{title}\n{row['text']}") or
                        any(term in search_key(alias) for alias in aliases.get(row["id"], ()))):
                    matches.append({"id": row["id"], "entityType": kind, "title": title,
                                    "snippet": row["text"][:240], "indexGraphRevision": revision})
        return self.app.page(matches, request, graphRevision=revision, indexGraphRevision=revision)

    def evidence_location(self, _, p, __):
        row = self.store.one("""
            SELECT e.*,c.source_revision_id,c.source_start,c.locator_json,r.source_id,s.status,s.active_revision_id FROM evidence e
            JOIN chunks c ON c.id=e.chunk_id JOIN source_revisions r ON r.id=c.source_revision_id
            JOIN sources s ON s.id=r.source_id WHERE e.notebook_id=? AND e.id=?
        """, p["notebookId"], p["evidenceId"])
        require(row, 404, "NOT_FOUND", "Evidence location not found in this notebook.")
        require(row["status"] not in ("deleted", "deleting"), 410, "SOURCE_CONTENT_UNAVAILABLE",
                "This source is no longer available.")
        first, last = row["source_start"] + row["start_cp"], row["source_start"] + row["end_cp"]
        locations = [{"page": item["page"], **({"box": item["box"]} if "box" in item else {})}
                     for item in json.loads(row["locator_json"]).get("pdf", [])
                     if first < item["end"] and item["start"] < last]
        return {"sourceId": row["source_id"], "sourceRevisionId": row["source_revision_id"],
                "chunkId": row["chunk_id"], "start": row["start_cp"], "end": row["end_cp"],
                **({"pdf": locations} if locations else {}),
                "isActiveRevision": row["active_revision_id"] == row["source_revision_id"]}

    def lookup(self, request, p, _):
        notebook = p["notebookId"]
        chunk = self.store.one("""
            SELECT c.*,s.status FROM chunks c JOIN source_revisions r ON r.id=c.source_revision_id
            JOIN sources s ON s.id=r.source_id WHERE c.notebook_id=? AND c.id=?
        """, notebook, request.query["chunkId"])
        require(chunk, 404, "NOT_FOUND", "Source chunk not found in this notebook.")
        require(chunk["status"] not in ("deleted", "deleting"), 410, "SOURCE_CONTENT_UNAVAILABLE",
                "This source is no longer available.")
        start, end = (int(float(request.query[name])) for name in ("start", "end"))
        require(start < end <= len(chunk["text"]) and end - start <= 300, 422, "INVALID_SELECTION",
                "Select between 1 and 300 code points inside this chunk.")
        key = identity_key(chunk["text"][start:end])
        require(key, 422, "INVALID_SELECTION", "Select nonblank source text.")
        occurrences = self.store.all("""
            SELECT DISTINCT co.id FROM evidence e JOIN chunks c ON c.id=e.chunk_id JOIN concepts co
            ON co.notebook_id=e.notebook_id AND co.status='active' AND
            (EXISTS(SELECT 1 FROM concept_mentions m WHERE m.concept_id=co.id AND m.evidence_id=e.id)
            OR EXISTS(SELECT 1 FROM concept_content_evidence ce JOIN concept_contents cc ON cc.id=ce.content_id
              WHERE cc.concept_id=co.id AND ce.evidence_id=e.id))
            WHERE e.notebook_id=? AND c.source_revision_id=? AND c.source_start+e.start_cp=?
            AND c.source_start+e.end_cp=? ORDER BY co.id LIMIT 1000
        """, notebook, chunk["source_revision_id"], chunk["source_start"] + start, chunk["source_start"] + end)
        aliases = self.accepted_aliases(notebook)
        candidates = []
        for row in self.store.all("SELECT id,names_json FROM concepts WHERE notebook_id=? AND status='active' ORDER BY id",
                                  notebook):
            if any(identity_key(name) == key for name in [*json.loads(row["names_json"]).values(), *aliases[row["id"]]]):
                candidates.append(row["id"])
        return {"occurrenceConceptIds": [row[0] for row in occurrences], "candidateConceptIds": candidates[:1000]}

    def tree(self, _, p, __):
        notebook = p["notebookId"]
        state = self.store.notebook(notebook)
        sources, parents, _ = concept_hierarchy(self.store, notebook)
        return {
            "graphRevision": state["graphRevision"],
            "notes": [
                {"id": note_id, "parentId": parents.get(note_id), "sourceId": next(iter(sources.get(note_id, ())), None)}
                for note_id in sorted(sources.keys() | parents.keys())
            ],
            "folders": [dict(r) for r in self.store.all(
                "SELECT id,name,parent_id AS parentId FROM topics WHERE notebook_id=? AND status='active' ORDER BY name,id",
                notebook,
            )],
            "placements": [dict(r) for r in self.store.all("""
                SELECT t.topic_id AS folderId,t.concept_id AS noteId FROM topic_concepts t
                JOIN topics p ON p.id=t.topic_id AND p.status='active' JOIN concepts c ON c.id=t.concept_id
                AND c.status='active' WHERE t.notebook_id=? ORDER BY t.topic_id,t.concept_id
            """, notebook)],
            "links": [dict(r) for r in self.store.all("""
                SELECT DISTINCT a.from_id AS fromId,a.to_id AS toId FROM analysis_links a
                JOIN concepts f ON f.id=a.from_id AND f.status='active'
                JOIN concepts t ON t.id=a.to_id AND t.status='active' WHERE a.notebook_id=? ORDER BY a.from_id,a.to_id
            """, notebook)],
        }

    def graph(self, request, p, _):
        notebook = p["notebookId"]
        kind, focus = request.query.get("kind", "notebook"), request.query.get("id")
        require(kind in ("notebook", "unfiled") or focus, 400, "INVALID_REQUEST", "Choose an item to open.")
        if kind == "concept":
            focus = resolve_concept(self.store, notebook, focus)
        hops = request.query.get("hops")
        require(hops is None or (kind == "concept" and hops in ("1", "2", "3")), 400,
                "INVALID_REQUEST", "Select a concept and a distance from one to three hops.")
        return project(self.store, notebook, kind, focus, request.query.get("lang", "vi"),
                       request.query.get("depth"), int(hops) if hops is not None else None,
                       request.query.get("browse"), request.query.get("drafts") == "hide")

    def review_semantic_group(self, _, p, body):
        semantic_topics.review(self.store, p["notebookId"], p["topicId"], body["firstId"],
                               body["secondId"], body["accepted"])
        return Reply(status=204)

    def relation_view(self, notebook, row):
        claims = []
        edge_type = row["type"]
        for claim in self.store.all("""SELECT c.*,COALESCE(sr.type,sc.type) AS type,sc.note,sc.structural
                                     FROM relation_claims c LEFT JOIN study_claims sc ON sc.claim_id=c.id
                                     LEFT JOIN semantic_relations sr ON sr.claim_id=c.id
                                     WHERE relation_id=? ORDER BY c.id""",
                                    row["id"]):
            edge_type = claim["type"] or edge_type
            claims.append({"id": claim["id"], **self.evidence_fields(claim, relation=True),
                           **({"note": claim["note"], "structural": bool(claim["structural"])} if claim["type"] else {})})
        return {"id": row["id"], "notebookId": notebook, "fromConceptId": row["from_concept_id"],
                "toConceptId": row["to_concept_id"], "type": edge_type, "labels": json.loads(row["labels_json"]),
                "revision": row["revision"], "claims": claims}

    def list_relations(self, request, p, _):
        notebook = p["notebookId"]
        rows = self.store.all("SELECT * FROM relations WHERE notebook_id=? ORDER BY id", notebook)
        return self.app.page([self.relation_view(notebook, row) for row in rows], request)

    def get_graph_relation(self, _, p, __):
        notebook = p["notebookId"]
        row = self.store.one("SELECT * FROM relations WHERE notebook_id=? AND id=?", notebook, p["relationId"])
        require(row, 404, "NOT_FOUND", "Graph relation not found in this notebook.")
        return self.relation_view(notebook, row)

    def history(self, request, p, _):
        notebook = p["notebookId"]
        rows = self.store.all("SELECT * FROM change_sets WHERE notebook_id=? ORDER BY graph_revision DESC,created_at DESC,id",
                              notebook)
        entries = []
        for row in rows:
            operation = row["operation_id"]
            prefix, _, reference = operation.partition(":")
            kind = {"plan": "extraction", "split": "split", "review": "review", "undo": "undo"}.get(prefix, "other")
            redacted = bool(row["redacted"])
            undone = bool(self.store.one("SELECT 1 FROM change_sets WHERE notebook_id=? AND operation_id=?",
                                         notebook, f"undo:{row['id']}"))
            audit = {} if redacted else json.loads(row["audit_json"])
            concepts = audit.get("undo", {}).get("before", {}).get("concepts", {})
            titles = []
            if kind == "extraction" and not redacted:
                titles = [item[0] for item in self.store.all("""
                    SELECT DISTINCT s.title FROM merge_plans p JOIN extraction_drafts d ON d.job_id=p.extraction_job_id
                    JOIN source_revisions r ON r.id IN (SELECT value FROM json_each(d.payload_json,'$.sourceRevisionIds'))
                    JOIN sources s ON s.id=r.source_id WHERE p.notebook_id=? AND p.id=? ORDER BY s.title
                """, notebook, reference)]
            entries.append({"id": row["id"], "kind": kind, "graphRevision": row["graph_revision"],
                            "createdAt": row["created_at"], "redacted": redacted, "undone": undone,
                            "sourceTitles": titles, **({"identityPlanId": reference} if prefix == "identity" else {}),
                            "canSplit": kind == "extraction" and not redacted and not undone
                            and any(image.get("row") for image in concepts.values())})
        return self.app.page(entries, request)
