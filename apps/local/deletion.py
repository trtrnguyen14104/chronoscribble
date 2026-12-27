import json
import logging
import re

from .contracts import Reply, compact, match_revision, new_id, require, stamp
from .study_extraction import remove_claims
from .semantic_contracts import remove_topic_references


LOG = logging.getLogger(__name__)
PENDING = "pending_delete/"
FILE_NAMES = {
    "blobs": re.compile(r"[a-f0-9]{64}"),
    "staging": re.compile(r"[a-f0-9-]{36}(?:\.part)?", re.IGNORECASE),
    "artifacts": re.compile(r"[a-f0-9-]{36}", re.IGNORECASE),
}


class Deletion:
    def __init__(self, app):
        self.app = app
        self.store = app.store

    def ids(self, query, *params):
        return {row[0] for row in self.store.all(query, *params)}

    def remove(self, table, column, ids):
        if ids:
            self.store.run(f"DELETE FROM {table} WHERE {column} IN (SELECT value FROM json_each(?))", compact(sorted(ids)))

    def queue_files(self, directory, names):
        parent = self.store.root / directory
        if names:
            require(parent.resolve() == parent, 422, "INVALID_WORKSPACE", "Invalid managed data directory.")
        for name in names:
            require(isinstance(name, str) and FILE_NAMES[directory].fullmatch(name), 422,
                    "INVALID_WORKSPACE", "Invalid managed data file.")
            self.store.run("INSERT OR IGNORE INTO app_meta VALUES (?, '')", f"{PENDING}{directory}/{name}")

    def clean_files(self):
        # The database deletion commits first. A locked file stays queued for the next launch or deletion.
        for row in self.store.all("SELECT key FROM app_meta WHERE key GLOB 'pending_delete/*'"):
            directory, _, name = row[0].removeprefix(PENDING).partition("/")
            if directory not in FILE_NAMES or not FILE_NAMES[directory].fullmatch(name):
                continue
            if directory != "blobs" or not self.store.one("SELECT 1 FROM blobs WHERE hash=?", name):
                path = self.store.root / directory / name
                try:
                    if path.parent.resolve() != path.parent:
                        continue
                    path.unlink(missing_ok=True)
                except OSError:
                    LOG.warning("A deleted item's managed file is still pending cleanup.")
                    continue
            self.store.run("DELETE FROM app_meta WHERE key=?", row[0])

    def check_idle(self, jobs):
        require(not self.app.active_writes, 409, "WORKSPACE_BUSY", "Wait for uploads or workspace operations to finish.")
        require(not self.store.one(
            "SELECT 1 FROM jobs WHERE id IN (SELECT value FROM json_each(?)) "
            "AND state IN ('queued','running','cancel_requested')", compact(sorted(jobs)),
        ), 409, "DELETION_BUSY", "Cancel or wait for the related jobs before deleting.")

    def remove_jobs(self, jobs):
        artifacts = self.ids("SELECT id FROM managed_artifacts WHERE job_id IN (SELECT value FROM json_each(?))",
                             compact(sorted(jobs)))
        self.queue_files("artifacts", artifacts)
        plans = self.ids("SELECT id FROM merge_plans WHERE extraction_job_id IN (SELECT value FROM json_each(?))",
                         compact(sorted(jobs)))
        self.remove("merge_plan_inputs", "plan_id", plans)
        self.remove("merge_plans", "id", plans)
        for table in ("managed_artifacts", "job_events", "extraction_drafts"):
            self.remove(table, "job_id", jobs)
        self.remove("jobs", "id", jobs)
        return artifacts

    def remove_uploads(self, uploads):
        self.queue_files("staging", uploads | {f"{identifier}.part" for identifier in uploads})
        self.remove("upload_receipts", "upload_id", uploads)
        self.remove("uploads", "id", uploads)

    def remove_blobs(self, blobs):
        unused = self.ids(
            "SELECT hash FROM blobs WHERE hash IN (SELECT value FROM json_each(?)) "
            "AND NOT EXISTS (SELECT 1 FROM source_revisions WHERE blob_hash=blobs.hash)", compact(sorted(blobs)),
        )
        self.queue_files("blobs", unused)
        self.remove("blobs", "hash", unused)

    def remove_receipts(self, identifiers):
        self.store.run(
            "DELETE FROM idempotency_receipts WHERE EXISTS (SELECT 1 FROM json_each(?) "
            "WHERE instr(path,value)>0 OR instr(response_json,value)>0)", compact(sorted(identifiers)),
        )

    def notebook(self, request, p, _):
        notebook = self.store.notebook(p["notebookId"])
        match_revision(request.headers.get("If-Match"), notebook["revision"])
        identifier = notebook["id"]
        jobs = self.ids("SELECT id FROM jobs WHERE notebook_id=?", identifier)
        self.check_idle(jobs)
        blobs = self.ids("SELECT blob_hash FROM source_revisions WHERE notebook_id=? AND blob_hash IS NOT NULL", identifier)
        uploads = self.ids("SELECT id FROM uploads WHERE notebook_id=?", identifier)
        artifacts = self.remove_jobs(jobs)
        self.remove_uploads(uploads)
        self.remove_receipts({identifier} | jobs | artifacts)
        self.remove("study_versions", "topic_id", self.ids("SELECT topic_id FROM study_maps WHERE notebook_id=?", identifier))
        self.remove("source_texts", "revision_id", self.ids("SELECT id FROM source_revisions WHERE notebook_id=?", identifier))
        self.store.run("PRAGMA defer_foreign_keys=ON")
        for table in (
            "study_maps", "study_highlights", "knowledge_split_plans", "identity_plans", "topic_group_suggestions",
            "topic_group_creations", "analysis_links", "outbox_events", "change_sets", "diagram_version_sources",
            "diagram_versions", "diagrams", "topic_sources", "topic_concepts", "topics", "concept_content_evidence",
            "concept_suggested_sources", "concept_mentions", "concept_aliases", "concept_contents",
            "relation_claim_evidence", "relation_claims", "relations", "concepts", "evidence", "chunks",
            "source_revisions", "sources",
        ):
            self.store.run(f"DELETE FROM {table} WHERE notebook_id=?", identifier)
        self.store.run("DELETE FROM notebooks WHERE id=?", identifier)
        self.remove_blobs(blobs)
        return Reply(status=204)

    def source(self, request, p, _):
        notebook, identifier = p["notebookId"], p["sourceId"]
        source = self.app.sources.source(notebook, identifier)
        match_revision(request.headers.get("If-Match"), source["revision"])
        revisions = self.store.all("SELECT id,blob_hash FROM source_revisions WHERE source_id=?", identifier)
        revision_ids = {row["id"] for row in revisions}
        chunks = self.ids("SELECT id FROM chunks WHERE source_revision_id IN (SELECT value FROM json_each(?))",
                          compact(sorted(revision_ids)))
        evidence = self.ids("SELECT id FROM evidence WHERE chunk_id IN (SELECT value FROM json_each(?))",
                            compact(sorted(chunks)))
        references = {identifier} | revision_ids | chunks | evidence
        semantic_ids = self.ids("""SELECT json_extract(n.value,'$.id')
                                FROM semantic_sources ss,json_each(ss.nodes_json) n WHERE ss.source_id=?""", identifier)
        jobs = self.ids("""SELECT j.id FROM jobs j LEFT JOIN extraction_drafts d ON d.job_id=j.id
            WHERE j.notebook_id=? AND EXISTS (SELECT 1 FROM json_each(?) WHERE
            instr(j.input_json,value)>0 OR instr(j.result_json,value)>0 OR instr(d.payload_json,value)>0)
        """, notebook, compact(sorted(references)))
        self.check_idle(jobs)
        uploads = self.ids("""SELECT u.id FROM uploads u LEFT JOIN upload_receipts r ON r.upload_id=u.id
            WHERE u.notebook_id=? AND (u.target_source_id=? OR json_extract(r.response_json,'$.source.id')=?)
        """, notebook, identifier, identifier)
        claims = self.ids("""SELECT sc.claim_id FROM study_claims sc
                          WHERE sc.chunk_id IN (SELECT value FROM json_each(?))""", compact(sorted(chunks)))
        remove_claims(self.store, claims, deleting_source=True)
        affected = self.remove_evidence(notebook, evidence)
        self.store.run("""
            DELETE FROM study_identity WHERE substr(fingerprint,1,36) IN (SELECT value FROM json_each(?))
            OR fingerprint GLOB ?
            OR concept_id IN (SELECT id FROM concepts WHERE notebook_id=? AND status='deleted')
        """, compact(sorted(chunks)), f"semantic:{identifier}:*", notebook)
        self.remove("semantic_topic_links", "first_id", semantic_ids)
        self.remove("semantic_topic_links", "second_id", semantic_ids)
        remove_topic_references(self.store, notebook, revision_ids)
        references |= affected
        jobs |= self.remove_snapshots(notebook, references)
        self.check_idle(jobs)
        artifacts = self.remove_jobs(jobs)
        self.remove_uploads(uploads)
        self.remove_receipts(references | jobs | uploads | artifacts)
        for table in ("knowledge_split_plans", "identity_plans", "topic_group_suggestions"):
            self.store.run(f"DELETE FROM {table} WHERE notebook_id=? AND EXISTS "
                           "(SELECT 1 FROM json_each(?) WHERE instr(payload_json,value)>0)",
                           notebook, compact(sorted(references | jobs)))
        self.store.run("""UPDATE change_sets SET audit_json='{}',redacted=1 WHERE notebook_id=?
            AND EXISTS (SELECT 1 FROM json_each(?) WHERE instr(audit_json,value)>0 OR instr(operation_id,value)>0)
        """, notebook, compact(sorted(references | jobs)))
        self.store.run("UPDATE topics SET revision=revision+1 WHERE id IN "
                       "(SELECT topic_id FROM topic_sources WHERE source_id=?)", identifier)
        self.store.run("UPDATE concepts SET revision=revision+1 WHERE id IN "
                       "(SELECT concept_id FROM concept_suggested_sources WHERE source_id=?)", identifier)
        self.remove("topic_sources", "source_id", {identifier})
        self.remove("concept_suggested_sources", "source_id", {identifier})
        self.remove("evidence", "id", evidence)
        self.remove("chunks", "id", chunks)
        self.remove("source_texts", "revision_id", revision_ids)
        self.remove("source_revisions", "id", revision_ids)
        self.remove("sources", "id", {identifier})
        self.remove_blobs({row["blob_hash"] for row in revisions if row["blob_hash"]})
        self.store.touch(notebook, True)
        graph_revision = self.store.notebook(notebook)["graphRevision"]
        self.store.run("INSERT INTO change_sets VALUES (?,?,?,?,?,0,?)", new_id(), notebook, graph_revision,
                       f"source.purged:{identifier}", compact({"action": "source.purged", "objectId": identifier}), stamp())
        return Reply(status=204)

    def remove_evidence(self, notebook, evidence):
        keys = compact(sorted(evidence))
        contents = self.store.all("""SELECT DISTINCT c.* FROM concept_contents c
            JOIN concept_content_evidence e ON e.content_id=c.id
            WHERE e.evidence_id IN (SELECT value FROM json_each(?))
        """, keys)
        concepts = {row["concept_id"] for row in contents} | self.ids(
            "SELECT concept_id FROM concept_mentions WHERE evidence_id IN (SELECT value FROM json_each(?))", keys,
        )
        removed_contents = {row["id"] for row in contents if row["origin"] != "user"}
        claims = self.store.all("""SELECT DISTINCT c.id,c.relation_id,c.origin FROM relation_claims c
            JOIN relation_claim_evidence e ON e.claim_id=c.id WHERE e.evidence_id IN (SELECT value FROM json_each(?))
        """, keys)
        removed_claims = {row["id"] for row in claims if row["origin"] != "user"}
        for table in ("concept_content_evidence", "concept_mentions", "relation_claim_evidence"):
            self.remove(table, "evidence_id", evidence)
        self.remove("concept_content_evidence", "content_id", removed_contents)
        self.remove("concept_contents", "id", removed_contents)
        retired = set()
        for concept in concepts:
            self.store.run("UPDATE concepts SET preferred_content_id=NULL WHERE id=? AND preferred_content_id IN "
                           "(SELECT value FROM json_each(?))", concept, compact(sorted(removed_contents)))
            names = {row["lang"]: row["name"] for row in contents
                     if row["concept_id"] == concept and row["id"] in removed_contents}
            row = self.store.one("""SELECT names_json,user_note FROM concepts WHERE id=? AND status='active'
                AND NOT EXISTS (SELECT 1 FROM concept_contents WHERE concept_id=concepts.id)
                AND NOT EXISTS (SELECT 1 FROM concept_mentions WHERE concept_id=concepts.id)
                AND NOT EXISTS (SELECT 1 FROM concept_aliases WHERE concept_id=concepts.id AND origin='user')
                AND NOT EXISTS (SELECT 1 FROM concept_name_edits WHERE concept_id=concepts.id)
            """, concept)
            if names and row and not (row["user_note"] or "").strip() and json.loads(row["names_json"]) == names:
                self.store.run("UPDATE concepts SET names_json='{}',status='deleted',content_status='mentioned_only',"
                               "revision=revision+1 WHERE id=?", concept)
                retired.add(concept)
            else:
                self.app.reviews.refresh_concept(notebook, concept)
        for table in ("topic_concepts", "concept_aliases", "concept_suggested_sources", "topic_group_creations"):
            self.remove(table, "concept_id", retired)
        for column in ("from_id", "to_id"):
            self.remove("analysis_links", column, retired)
        orphan_relations = self.ids("""SELECT id FROM relations WHERE notebook_id=? AND (
            from_concept_id IN (SELECT value FROM json_each(?)) OR to_concept_id IN (SELECT value FROM json_each(?)))
        """, notebook, compact(sorted(retired)), compact(sorted(retired)))
        removed_claims |= self.ids("SELECT id FROM relation_claims WHERE relation_id IN (SELECT value FROM json_each(?))",
                                   compact(sorted(orphan_relations)))
        self.remove("relation_claim_evidence", "claim_id", removed_claims)
        self.remove("relation_claims", "id", removed_claims)
        relations = {row["relation_id"] for row in claims} | orphan_relations
        self.store.run("DELETE FROM relations WHERE id IN (SELECT value FROM json_each(?)) "
                       "AND NOT EXISTS (SELECT 1 FROM relation_claims WHERE relation_id=relations.id)", compact(sorted(relations)))
        self.store.run("UPDATE relations SET revision=revision+1 WHERE id IN (SELECT value FROM json_each(?))",
                       compact(sorted(relations)))
        return removed_contents | concepts | relations | removed_claims

    def remove_snapshots(self, notebook, references):
        keys = compact(sorted(references))
        study_maps = self.ids("""SELECT m.topic_id FROM study_maps m WHERE m.notebook_id=?
            AND EXISTS (SELECT 1 FROM json_each(?) WHERE instr(m.source_ids,value)>0 OR EXISTS (
                SELECT 1 FROM study_versions v WHERE v.topic_id=m.topic_id AND instr(v.scene,value)>0))
        """, notebook, keys)
        self.store.run("""DELETE FROM study_highlights WHERE notebook_id=?
            AND EXISTS (SELECT 1 FROM json_each(?) WHERE instr(target,value)>0)
        """, notebook, compact(sorted(references | study_maps)))
        self.remove("study_versions", "topic_id", study_maps)
        self.remove("study_maps", "topic_id", study_maps)
        versions = self.ids("""SELECT d.id FROM diagram_versions d WHERE d.notebook_id=?
            AND EXISTS (SELECT 1 FROM json_each(?) WHERE instr(d.scene_json,value)>0 OR instr(d.scope_snapshot_json,value)>0
                OR EXISTS (SELECT 1 FROM diagram_version_sources s WHERE s.diagram_version_id=d.id AND s.source_revision_id=value))
        """, notebook, keys)
        self.store.run("""UPDATE diagrams SET current_version_id=NULL,status='redacted',revision=revision+1
            WHERE notebook_id=? AND current_version_id IN (SELECT value FROM json_each(?))
        """, notebook, compact(sorted(versions)))
        self.remove("diagram_version_sources", "diagram_version_id", versions)
        self.remove("diagram_versions", "id", versions)
        # Older export jobs kept only a cache hash, so their source versions cannot be identified.
        return self.ids("""SELECT id FROM jobs WHERE notebook_id=? AND (
            (kind IN ('diagram_generate','diagram_update') AND EXISTS (SELECT 1 FROM json_each(?) WHERE
                instr(input_json,value)>0 OR instr(result_json,value)>0))
            OR (kind='export' AND (json_extract(input_json,'$.diagramVersionId') IN (SELECT value FROM json_each(?))
                OR (? AND json_extract(input_json,'$.diagramVersionId') IS NULL))))
        """, notebook, compact(sorted(references | versions)), compact(sorted(versions)), bool(versions))
