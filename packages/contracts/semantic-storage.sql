CREATE TABLE semantic_sources (
    source_id TEXT PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
    revision_id TEXT NOT NULL REFERENCES source_revisions(id) ON DELETE CASCADE,
    nodes_json TEXT NOT NULL CHECK(json_valid(nodes_json))
);

CREATE TABLE semantic_relations (
    claim_id TEXT PRIMARY KEY REFERENCES relation_claims(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK(type IN ('causes','compares_with'))
);

CREATE TABLE semantic_topic_links (
    topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    first_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    second_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK(state IN ('suggested','accepted','dismissed','needs_review','different')),
    PRIMARY KEY(topic_id, first_id, second_id),
    CHECK(first_id < second_id)
);
