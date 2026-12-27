CREATE TABLE semantic_sources (
    notebook_id TEXT NOT NULL,
    source_id TEXT NOT NULL PRIMARY KEY,
    revision_id TEXT NOT NULL,
    nodes_json TEXT NOT NULL CHECK(json_valid(nodes_json)),
    FOREIGN KEY(notebook_id,source_id) REFERENCES sources(notebook_id,id) ON DELETE CASCADE,
    FOREIGN KEY(notebook_id,source_id,revision_id) REFERENCES source_revisions(notebook_id,source_id,id) ON DELETE CASCADE
);

CREATE TABLE semantic_relations (
    claim_id TEXT PRIMARY KEY REFERENCES relation_claims(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK(type IN ('causes','compares_with'))
);

CREATE TABLE semantic_topic_links (
    notebook_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    first_id TEXT NOT NULL,
    second_id TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('suggested','accepted','dismissed','needs_review','different')),
    PRIMARY KEY(topic_id, first_id, second_id),
    FOREIGN KEY(notebook_id,topic_id) REFERENCES topics(notebook_id,id) ON DELETE CASCADE,
    FOREIGN KEY(notebook_id,first_id) REFERENCES concepts(notebook_id,id) ON DELETE CASCADE,
    FOREIGN KEY(notebook_id,second_id) REFERENCES concepts(notebook_id,id) ON DELETE CASCADE,
    CHECK(first_id < second_id)
);

CREATE TABLE semantic_embeddings (
    revision_id TEXT NOT NULL REFERENCES source_revisions(id) ON DELETE CASCADE,
    text_hash TEXT NOT NULL CHECK(length(text_hash)=64),
    model_hash TEXT NOT NULL CHECK(length(model_hash)=64),
    vector BLOB NOT NULL CHECK(typeof(vector)='blob' AND length(vector)=1536),
    PRIMARY KEY(revision_id, text_hash)
) WITHOUT ROWID;
