-- Baseline schema for a NEW local workspace. Not an in-place v1 migration.
-- Domain services must also enforce INV-01 through INV-18 and JSON Schema.
PRAGMA foreign_keys = ON;

CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO app_meta(key,value) VALUES ('schema_version','2');
CREATE TABLE app_preferences (
 id INTEGER PRIMARY KEY CHECK(id=1), ui_lang TEXT NOT NULL CHECK(ui_lang IN ('vi','en')),
 output_lang TEXT NOT NULL CHECK(output_lang IN ('vi','en','auto')),
 auto_analyze INTEGER NOT NULL CHECK(auto_analyze IN (0,1)), auto_group INTEGER NOT NULL CHECK(auto_group IN (0,1)),
 auto_create_topics INTEGER NOT NULL CHECK(auto_create_topics IN (0,1)),
 allow_inferred INTEGER NOT NULL CHECK(allow_inferred IN (0,1)), revision INTEGER NOT NULL CHECK(revision>0),
 CHECK(auto_create_topics=0 OR auto_group=1)
);
CREATE TABLE runtime_settings (
 id INTEGER PRIMARY KEY CHECK(id=1), provider TEXT NOT NULL CHECK(provider='ollama_local'), endpoint TEXT NOT NULL,
 model TEXT NOT NULL, digest TEXT, context_tokens INTEGER NOT NULL CHECK(context_tokens>=1024),
 output_tokens INTEGER NOT NULL CHECK(output_tokens>=256), thinking INTEGER NOT NULL CHECK(thinking=0),
 revision INTEGER NOT NULL CHECK(revision>0)
);

CREATE TABLE notebooks (
 id TEXT PRIMARY KEY, name TEXT NOT NULL CHECK(length(name)>0),
 graph_revision INTEGER NOT NULL DEFAULT 0 CHECK(graph_revision>=0),
 revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, automation_json TEXT NOT NULL CHECK(json_valid(automation_json))
);
CREATE TABLE blobs (
 hash TEXT PRIMARY KEY CHECK(length(hash)=64), byte_size INTEGER NOT NULL CHECK(byte_size>=0), created_at TEXT NOT NULL
);
CREATE TABLE sources (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, title TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('pdf','markdown','text','url','image','agent')),
 added_by TEXT NOT NULL CHECK(added_by IN ('user','agent','extension')),
 status TEXT NOT NULL CHECK(status IN ('importing','processing','ready','needs_ocr','failed','deleting','deleted')),
 source_lang TEXT NOT NULL CHECK(source_lang IN ('vi','en','mixed','unknown')),
 url TEXT, active_revision_id TEXT, revision INTEGER NOT NULL CHECK(revision>0), added_at TEXT NOT NULL,
 UNIQUE(notebook_id,id), FOREIGN KEY(notebook_id) REFERENCES notebooks(id),
 FOREIGN KEY(notebook_id,id,active_revision_id) REFERENCES source_revisions(notebook_id,source_id,id) DEFERRABLE INITIALLY DEFERRED,
 CHECK(status<>'ready' OR active_revision_id IS NOT NULL)
);
CREATE TABLE source_revisions (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, source_id TEXT NOT NULL, ordinal INTEGER NOT NULL CHECK(ordinal>0),
 content_hash TEXT NOT NULL CHECK(length(content_hash)=64), blob_hash TEXT, parser_version TEXT NOT NULL,
 media_type TEXT NOT NULL, byte_size INTEGER NOT NULL CHECK(byte_size>=0), created_at TEXT NOT NULL,
 UNIQUE(notebook_id,id), UNIQUE(notebook_id,source_id,id), UNIQUE(notebook_id,source_id,ordinal),
 FOREIGN KEY(notebook_id,source_id) REFERENCES sources(notebook_id,id) DEFERRABLE INITIALLY DEFERRED,
 FOREIGN KEY(blob_hash) REFERENCES blobs(hash)
);
CREATE TABLE uploads (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, file_name TEXT NOT NULL, media_type TEXT NOT NULL,
 byte_size INTEGER NOT NULL CHECK(byte_size>0), expected_sha256 TEXT,
 status TEXT NOT NULL CHECK(status IN ('pending','uploaded','finalized','canceled')),
 topic_id TEXT, target_source_id TEXT, target_concept_id TEXT, expires_at TEXT NOT NULL,
 FOREIGN KEY(notebook_id) REFERENCES notebooks(id),
 FOREIGN KEY(notebook_id,topic_id) REFERENCES topics(notebook_id,id),
 FOREIGN KEY(notebook_id,target_source_id) REFERENCES sources(notebook_id,id),
 FOREIGN KEY(notebook_id,target_concept_id) REFERENCES concepts(notebook_id,id)
);
CREATE TABLE chunks (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, source_revision_id TEXT NOT NULL,
 chunk_index INTEGER NOT NULL CHECK(chunk_index>=0), text TEXT NOT NULL, text_hash TEXT NOT NULL CHECK(length(text_hash)=64),
 source_start INTEGER NOT NULL CHECK(source_start>=0), source_end INTEGER NOT NULL,
 locator_json TEXT NOT NULL CHECK(json_valid(locator_json)),
 CHECK(source_end>source_start), CHECK(length(text)=source_end-source_start),
 UNIQUE(notebook_id,id), UNIQUE(source_revision_id,chunk_index),
 FOREIGN KEY(notebook_id,source_revision_id) REFERENCES source_revisions(notebook_id,id)
);
CREATE TABLE evidence (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, chunk_id TEXT NOT NULL,
 start_cp INTEGER NOT NULL CHECK(start_cp>=0), end_cp INTEGER NOT NULL CHECK(end_cp>start_cp), quote TEXT NOT NULL,
 match_status TEXT NOT NULL CHECK(match_status IN ('exact','normalized','failed')),
 review_status TEXT NOT NULL CHECK(review_status IN ('pending','accepted','rejected')),
 reviewer TEXT CHECK(reviewer='local_owner'), reviewed_at TEXT, revision INTEGER NOT NULL CHECK(revision>0),
 UNIQUE(notebook_id,id), FOREIGN KEY(notebook_id,chunk_id) REFERENCES chunks(notebook_id,id),
 CHECK(review_status<>'accepted' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL AND match_status<>'failed'))
);
CREATE TRIGGER evidence_anchor_insert BEFORE INSERT ON evidence
BEGIN
 SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM chunks c WHERE c.id=NEW.chunk_id AND c.notebook_id=NEW.notebook_id
   AND NEW.end_cp<=length(c.text) AND NEW.quote=substr(c.text,NEW.start_cp+1,NEW.end_cp-NEW.start_cp))
   THEN RAISE(ABORT,'EVIDENCE_MISMATCH') END;
END;
CREATE TRIGGER evidence_anchor_immutable BEFORE UPDATE OF chunk_id,start_cp,end_cp,quote ON evidence
BEGIN SELECT RAISE(ABORT,'EVIDENCE_ANCHOR_IMMUTABLE'); END;

CREATE TABLE concepts (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, names_json TEXT NOT NULL CHECK(json_valid(names_json)),
 content_status TEXT NOT NULL CHECK(content_status IN ('mentioned_only','explained')),
 status TEXT NOT NULL CHECK(status IN ('active','merged','deleted')),
 merged_into_concept_id TEXT, preferred_content_id TEXT, user_note TEXT,
 revision INTEGER NOT NULL CHECK(revision>0), UNIQUE(notebook_id,id),
 FOREIGN KEY(notebook_id) REFERENCES notebooks(id),
 FOREIGN KEY(notebook_id,merged_into_concept_id) REFERENCES concepts(notebook_id,id) DEFERRABLE INITIALLY DEFERRED,
 FOREIGN KEY(notebook_id,id,preferred_content_id) REFERENCES concept_contents(notebook_id,concept_id,id) DEFERRABLE INITIALLY DEFERRED,
 CHECK(status<>'merged' OR merged_into_concept_id IS NOT NULL),
 CHECK(merged_into_concept_id IS NULL OR merged_into_concept_id<>id)
);
CREATE TABLE concept_aliases (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, concept_id TEXT NOT NULL, text TEXT NOT NULL,
 lang TEXT CHECK(lang IN ('vi','en')), origin TEXT NOT NULL CHECK(origin IN ('user','extracted')),
 accepted INTEGER NOT NULL CHECK(accepted IN (0,1)),
 FOREIGN KEY(notebook_id,concept_id) REFERENCES concepts(notebook_id,id)
);
CREATE TABLE concept_contents (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, concept_id TEXT NOT NULL,
 lang TEXT NOT NULL CHECK(lang IN ('vi','en')), name TEXT NOT NULL, summary TEXT NOT NULL,
 content_status TEXT NOT NULL CHECK(content_status IN ('mentioned_only','explained')),
 origin TEXT NOT NULL CHECK(origin IN ('extracted','user','translation')),
 review_status TEXT NOT NULL CHECK(review_status IN ('pending','accepted','rejected')),
 reviewer TEXT CHECK(reviewer='local_owner'), reviewed_at TEXT,
 UNIQUE(notebook_id,id), UNIQUE(notebook_id,concept_id,id),
 FOREIGN KEY(notebook_id,concept_id) REFERENCES concepts(notebook_id,id) DEFERRABLE INITIALLY DEFERRED,
 CHECK(review_status<>'accepted' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL))
);
CREATE TABLE concept_content_evidence (
 notebook_id TEXT NOT NULL, content_id TEXT NOT NULL, evidence_id TEXT NOT NULL,
 PRIMARY KEY(content_id,evidence_id), FOREIGN KEY(notebook_id,content_id) REFERENCES concept_contents(notebook_id,id),
 FOREIGN KEY(notebook_id,evidence_id) REFERENCES evidence(notebook_id,id)
);
CREATE TABLE concept_suggested_sources (
 notebook_id TEXT NOT NULL, concept_id TEXT NOT NULL, source_id TEXT NOT NULL,
 PRIMARY KEY(concept_id,source_id), FOREIGN KEY(notebook_id,concept_id) REFERENCES concepts(notebook_id,id),
 FOREIGN KEY(notebook_id,source_id) REFERENCES sources(notebook_id,id)
);
CREATE TABLE concept_mentions (
 notebook_id TEXT NOT NULL, concept_id TEXT NOT NULL, evidence_id TEXT NOT NULL,
 PRIMARY KEY(concept_id,evidence_id), FOREIGN KEY(notebook_id,concept_id) REFERENCES concepts(notebook_id,id),
 FOREIGN KEY(notebook_id,evidence_id) REFERENCES evidence(notebook_id,id)
);
CREATE TABLE relations (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, from_concept_id TEXT NOT NULL, to_concept_id TEXT NOT NULL,
 type TEXT NOT NULL CHECK(type IN ('includes','prerequisite','leads_to','alternative','uses','other')),
 labels_json TEXT NOT NULL CHECK(json_valid(labels_json)), revision INTEGER NOT NULL CHECK(revision>0),
 UNIQUE(notebook_id,id), FOREIGN KEY(notebook_id,from_concept_id) REFERENCES concepts(notebook_id,id),
 FOREIGN KEY(notebook_id,to_concept_id) REFERENCES concepts(notebook_id,id), CHECK(from_concept_id<>to_concept_id)
);
-- Ordinary API edits cannot change relation meaning. Knowledge merge may remap
-- equivalent endpoint identities atomically, subject to domain validation.
CREATE TABLE relation_claims (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, relation_id TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN ('stated','inferred','user')),
 review_status TEXT NOT NULL CHECK(review_status IN ('pending','accepted','rejected')),
 reviewer TEXT CHECK(reviewer='local_owner'), reviewed_at TEXT,
 UNIQUE(notebook_id,id), FOREIGN KEY(notebook_id,relation_id) REFERENCES relations(notebook_id,id),
 CHECK(review_status<>'accepted' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL))
);
CREATE TABLE relation_claim_evidence (
 notebook_id TEXT NOT NULL, claim_id TEXT NOT NULL, evidence_id TEXT NOT NULL,
 PRIMARY KEY(claim_id,evidence_id), FOREIGN KEY(notebook_id,claim_id) REFERENCES relation_claims(notebook_id,id),
 FOREIGN KEY(notebook_id,evidence_id) REFERENCES evidence(notebook_id,id)
);
CREATE TABLE topics (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, name TEXT NOT NULL, parent_id TEXT,
 status TEXT NOT NULL CHECK(status IN ('active','deleted')), revision INTEGER NOT NULL CHECK(revision>0),
 UNIQUE(notebook_id,id), FOREIGN KEY(notebook_id) REFERENCES notebooks(id),
 FOREIGN KEY(notebook_id,parent_id) REFERENCES topics(notebook_id,id), CHECK(parent_id IS NULL OR parent_id<>id)
);
CREATE TABLE topic_sources (
 notebook_id TEXT NOT NULL, topic_id TEXT NOT NULL, source_id TEXT NOT NULL,
 PRIMARY KEY(topic_id,source_id), FOREIGN KEY(notebook_id,topic_id) REFERENCES topics(notebook_id,id),
 FOREIGN KEY(notebook_id,source_id) REFERENCES sources(notebook_id,id)
);
CREATE TABLE topic_concepts (
 notebook_id TEXT NOT NULL, topic_id TEXT NOT NULL, concept_id TEXT NOT NULL,
 PRIMARY KEY(topic_id,concept_id), FOREIGN KEY(notebook_id,topic_id) REFERENCES topics(notebook_id,id),
 FOREIGN KEY(notebook_id,concept_id) REFERENCES concepts(notebook_id,id)
);
CREATE TABLE diagrams (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, name TEXT NOT NULL, goal TEXT,
 scope_json TEXT NOT NULL CHECK(json_valid(scope_json)),
 status TEXT NOT NULL CHECK(status IN ('draft','ready','stale','missing_dependency','redacted')),
 current_version_id TEXT, revision INTEGER NOT NULL CHECK(revision>0), created_at TEXT NOT NULL,
 UNIQUE(notebook_id,id), FOREIGN KEY(notebook_id) REFERENCES notebooks(id),
 FOREIGN KEY(notebook_id,id,current_version_id) REFERENCES diagram_versions(notebook_id,diagram_id,id) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE diagram_versions (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, diagram_id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
 input_graph_revision INTEGER NOT NULL CHECK(input_graph_revision>=0), scope_snapshot_json TEXT NOT NULL CHECK(json_valid(scope_snapshot_json)),
 goal_snapshot TEXT, dependency_fingerprint TEXT NOT NULL CHECK(length(dependency_fingerprint)=64),
 scene_json TEXT NOT NULL CHECK(json_valid(scene_json)), redacted INTEGER NOT NULL CHECK(redacted IN (0,1)), created_at TEXT NOT NULL,
 UNIQUE(notebook_id,id), UNIQUE(notebook_id,diagram_id,id), UNIQUE(diagram_id,version),
 FOREIGN KEY(notebook_id,diagram_id) REFERENCES diagrams(notebook_id,id) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE diagram_version_sources (
 notebook_id TEXT NOT NULL, diagram_version_id TEXT NOT NULL, source_revision_id TEXT NOT NULL,
 PRIMARY KEY(diagram_version_id,source_revision_id),
 FOREIGN KEY(notebook_id,diagram_version_id) REFERENCES diagram_versions(notebook_id,id),
 FOREIGN KEY(notebook_id,source_revision_id) REFERENCES source_revisions(notebook_id,id)
);
CREATE TRIGGER scene_version_immutable BEFORE UPDATE ON diagram_versions
WHEN NOT (OLD.redacted=0 AND NEW.redacted=1 AND NEW.id=OLD.id AND NEW.notebook_id=OLD.notebook_id
 AND NEW.diagram_id=OLD.diagram_id AND NEW.version=OLD.version AND NEW.created_at=OLD.created_at
 AND NEW.input_graph_revision=OLD.input_graph_revision AND NEW.scope_snapshot_json=OLD.scope_snapshot_json
 AND NEW.goal_snapshot IS OLD.goal_snapshot)
BEGIN SELECT RAISE(ABORT,'DIAGRAM_VERSION_IMMUTABLE'); END;

CREATE TABLE jobs (
 id TEXT PRIMARY KEY, notebook_id TEXT,
 kind TEXT NOT NULL CHECK(kind IN ('ingest','extract','diagram_generate','diagram_update','export','runtime_test','backup','restore_validate','restore_apply','purge')),
 state TEXT NOT NULL CHECK(state IN ('queued','running','cancel_requested','succeeded','failed','canceled')),
 attempt_count INTEGER NOT NULL CHECK(attempt_count>=0), input_hash TEXT NOT NULL CHECK(length(input_hash)=64),
 input_json TEXT NOT NULL CHECK(json_valid(input_json)), progress_json TEXT NOT NULL CHECK(json_valid(progress_json)),
 result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)), error_json TEXT CHECK(error_json IS NULL OR json_valid(error_json)),
 lease_owner TEXT, lease_until TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(notebook_id) REFERENCES notebooks(id)
);
CREATE TABLE job_events (
 id TEXT PRIMARY KEY, job_id TEXT NOT NULL, seq INTEGER NOT NULL CHECK(seq>0), type TEXT NOT NULL, at TEXT NOT NULL,
 payload_json TEXT NOT NULL CHECK(json_valid(payload_json)), UNIQUE(job_id,seq), FOREIGN KEY(job_id) REFERENCES jobs(id)
);
CREATE TABLE extraction_drafts (
 job_id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, input_graph_revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL CHECK(json_valid(payload_json)), FOREIGN KEY(job_id) REFERENCES jobs(id), FOREIGN KEY(notebook_id) REFERENCES notebooks(id)
);
CREATE TABLE merge_plans (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, extraction_job_id TEXT NOT NULL, base_graph_revision INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('draft','needs_review','ready','committed','invalidated')),
 payload_json TEXT NOT NULL CHECK(json_valid(payload_json)), revision INTEGER NOT NULL CHECK(revision>0),
 FOREIGN KEY(notebook_id) REFERENCES notebooks(id), FOREIGN KEY(extraction_job_id) REFERENCES extraction_drafts(job_id)
);
CREATE TABLE change_sets (
 id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL, graph_revision INTEGER NOT NULL,
 operation_id TEXT NOT NULL UNIQUE, audit_json TEXT NOT NULL CHECK(json_valid(audit_json)), redacted INTEGER NOT NULL CHECK(redacted IN (0,1)),
 created_at TEXT NOT NULL, FOREIGN KEY(notebook_id) REFERENCES notebooks(id)
);
CREATE TABLE outbox_events (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE, notebook_id TEXT, type TEXT NOT NULL,
 payload_json TEXT NOT NULL CHECK(json_valid(payload_json)), created_at TEXT NOT NULL, published_at TEXT,
 FOREIGN KEY(notebook_id) REFERENCES notebooks(id)
);
CREATE TABLE idempotency_receipts (
 owner TEXT NOT NULL CHECK(owner='local_owner'), method TEXT NOT NULL, path TEXT NOT NULL, key TEXT NOT NULL,
 request_hash TEXT NOT NULL CHECK(length(request_hash)=64), http_status INTEGER NOT NULL,
 response_json TEXT NOT NULL CHECK(json_valid(response_json)), created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
 PRIMARY KEY(owner,method,path,key)
);
CREATE TABLE managed_artifacts (
 id TEXT PRIMARY KEY, job_id TEXT, media_type TEXT NOT NULL, byte_size INTEGER NOT NULL CHECK(byte_size>=0),
 sha256 TEXT NOT NULL CHECK(length(sha256)=64), created_at TEXT NOT NULL, expires_at TEXT,
 FOREIGN KEY(job_id) REFERENCES jobs(id)
);
CREATE INDEX sources_notebook_status ON sources(notebook_id,status);
CREATE INDEX chunks_revision_index ON chunks(source_revision_id,chunk_index);
CREATE INDEX concept_aliases_lookup ON concept_aliases(notebook_id,text);
CREATE INDEX relation_from ON relations(notebook_id,from_concept_id);
CREATE INDEX relation_to ON relations(notebook_id,to_concept_id);
CREATE INDEX topics_parent ON topics(notebook_id,parent_id);
CREATE INDEX jobs_state_lease ON jobs(state,lease_until);
CREATE INDEX jobs_input_hash ON jobs(input_hash);
CREATE INDEX outbox_pending ON outbox_events(published_at,seq);
