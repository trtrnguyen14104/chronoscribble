from .contracts import compact, match_revision, new_id, require, stamp


class Reviews:
    def __init__(self, app):
        self.store = app.store
        self.content = app.content
        self.handlers = {
            "getEvidence": lambda _, p, __: self.evidence(p["notebookId"], p["evidenceId"]),
            "reviewEvidence": self.review_evidence,
            "reviewConceptContent": self.review_content,
            "reviewRelationClaim": self.review_claim,
        }

    def evidence(self, notebook, evidence_id):
        row = self.store.one("SELECT * FROM evidence WHERE notebook_id=? AND id=?", notebook, evidence_id)
        require(row, 404, "NOT_FOUND", "Evidence not found.")
        return {"id": evidence_id, "notebookId": notebook, "chunkId": row["chunk_id"],
                "start": row["start_cp"], "end": row["end_cp"], "quote": row["quote"], "matchStatus": row["match_status"],
                "reviewStatus": row["review_status"], **self.content.review_fields(row), "revision": row["revision"]}

    def audit(self, notebook, action, identifier, before, after):
        self.store.touch(notebook, True)
        change = new_id()
        revision = self.store.notebook(notebook)["graphRevision"]
        audit = {"action": action, "objectId": identifier, "beforeStatus": before, "afterStatus": after,
                 "actor": "local_owner"}
        self.store.run("INSERT INTO change_sets VALUES (?,?,?,?,?,0,?)",
                       change, notebook, revision, f"review:{change}", compact(audit), stamp())
        self.store.run("INSERT INTO outbox_events (event_id,notebook_id,type,payload_json,created_at) VALUES (?,?,?,?,?)",
                       new_id(), notebook, "graph.committed", compact({"changeId": change, "graphRevision": revision}), stamp())

    def active_chunk(self, notebook, chunk):
        return self.store.one("""
            SELECT 1 FROM chunks c JOIN sources s ON s.active_revision_id=c.source_revision_id
            WHERE c.id=? AND c.notebook_id=? AND s.status='ready'
        """, chunk, notebook)

    def check_accepted(self, notebook, evidence_ids):
        for evidence_id in evidence_ids:
            evidence = self.evidence(notebook, evidence_id)
            require(evidence["reviewStatus"] == "accepted", 409, "EVIDENCE_REVIEW_REQUIRED",
                    "Accept the supporting source quotations before accepting this interpretation.")
            require(self.active_chunk(notebook, evidence["chunkId"]), 409, "STALE_SOURCE",
                    "The supporting source revision is no longer active.")

    def refresh_concept(self, notebook, concept):
        explained = self.store.one("""
            SELECT cc.id FROM concept_contents cc WHERE cc.notebook_id=? AND cc.concept_id=?
            AND cc.content_status='explained' AND cc.review_status='accepted' AND
            (cc.origin='user' OR (
                EXISTS (SELECT 1 FROM concept_content_evidence ce WHERE ce.content_id=cc.id)
                AND NOT EXISTS (
                    SELECT 1 FROM concept_content_evidence ce JOIN evidence e ON e.id=ce.evidence_id
                    JOIN chunks c ON c.id=e.chunk_id
                    LEFT JOIN sources s ON s.active_revision_id=c.source_revision_id AND s.status='ready'
                    WHERE ce.content_id=cc.id AND (e.review_status<>'accepted' OR e.match_status='failed' OR s.id IS NULL)
                )
            )) LIMIT 1
        """, notebook, concept)
        self.store.run("UPDATE concepts SET content_status=?,revision=revision+1 WHERE id=? AND notebook_id=?",
                       "explained" if explained else "mentioned_only", concept, notebook)

    def review_evidence(self, request, p, body):
        notebook, evidence_id = p["notebookId"], p["evidenceId"]
        previous = self.evidence(notebook, evidence_id)
        match_revision(request.headers.get("If-Match"), previous["revision"])
        decision = body["decision"]
        require(previous["matchStatus"] != "failed" or decision != "accepted", 422, "EVIDENCE_MISMATCH",
                "Unmatched evidence cannot be accepted.")
        require(decision == "rejected" or self.active_chunk(notebook, previous["chunkId"]), 409, "STALE_SOURCE",
                "The evidence no longer refers to the active source revision.")
        self.store.run("UPDATE evidence SET review_status=?,reviewer='local_owner',reviewed_at=?,revision=revision+1 WHERE id=?",
                       decision, stamp(), evidence_id)
        for row in self.store.all("SELECT DISTINCT cc.concept_id FROM concept_contents cc "
                                  "JOIN concept_content_evidence ce ON ce.content_id=cc.id WHERE ce.evidence_id=?", evidence_id):
            self.refresh_concept(notebook, row[0])
        self.audit(notebook, "evidence.review", evidence_id, previous["reviewStatus"], decision)
        return self.evidence(notebook, evidence_id)

    def review_content(self, request, p, body):
        notebook, concept, content_id = p["notebookId"], p["conceptId"], p["contentId"]
        previous = self.content.concept(notebook, concept)
        match_revision(request.headers.get("If-Match"), previous["revision"])
        content = next((item for item in previous["contents"] if item["id"] == content_id), None)
        require(content, 404, "NOT_FOUND", "Concept content not found.")
        decision = body["decision"]
        if decision == "accepted" and content["origin"] != "user":
            self.check_accepted(notebook, content["evidenceIds"])
        self.store.run("UPDATE concept_contents SET review_status=?,reviewer='local_owner',reviewed_at=? "
                       "WHERE id=? AND notebook_id=?", decision, stamp(), content_id, notebook)
        self.refresh_concept(notebook, concept)
        self.audit(notebook, "content.review", content_id, content["reviewStatus"], decision)
        return self.content.concept(notebook, concept)

    def review_claim(self, request, p, body):
        notebook, relation_id, claim_id = p["notebookId"], p["relationId"], p["claimId"]
        row = self.store.one("SELECT * FROM relations WHERE notebook_id=? AND id=?", notebook, relation_id)
        require(row, 404, "NOT_FOUND", "Relation not found.")
        relation = self.content.relation_view(notebook, row)
        match_revision(request.headers.get("If-Match"), relation["revision"])
        claim = next((item for item in relation["claims"] if item["id"] == claim_id), None)
        require(claim, 404, "NOT_FOUND", "Relation claim not found.")
        decision = body["decision"]
        if decision == "accepted" and claim["origin"] == "stated":
            require(claim["evidenceIds"], 422, "EVIDENCE_MISMATCH", "Stated claims require source evidence.")
            self.check_accepted(notebook, claim["evidenceIds"])
        self.store.run("UPDATE relation_claims SET review_status=?,reviewer='local_owner',reviewed_at=? "
                       "WHERE id=? AND notebook_id=?", decision, stamp(), claim_id, notebook)
        self.store.run("UPDATE relations SET revision=revision+1 WHERE id=?", relation_id)
        self.audit(notebook, "claim.review", claim_id, claim["reviewStatus"], decision)
        return self.content.get_graph_relation(request, p, body)
