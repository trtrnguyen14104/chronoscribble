import json
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
from math import ceil, isqrt

from .contracts import require
from . import semantic_topics


def localized(encoded, lang):
    labels = json.loads(encoded)
    return labels.get(lang, labels.get("vi", labels.get("en", "")))


def resolve_concept(store, notebook_id, concept_id):
    seen = set()
    while True:
        require(concept_id not in seen, 409, "INVALID_REDIRECT", "Concept redirects contain a cycle.")
        seen.add(concept_id)
        row = store.one("SELECT status,merged_into_concept_id FROM concepts WHERE notebook_id=? AND id=?",
                        notebook_id, concept_id)
        require(row and row["status"] != "deleted", 404, "NOT_FOUND", "Concept not found.")
        if row["status"] == "active":
            return concept_id
        concept_id = row["merged_into_concept_id"]


# Keep the previous graph visible until its replacement has completed.
VISIBLE_REVISION = """(s.active_revision_id=k.source_revision_id OR EXISTS (
              SELECT 1 FROM jobs j WHERE j.id=(
                  SELECT last.id FROM jobs last WHERE last.notebook_id=s.notebook_id AND last.kind='extract'
                  AND json_extract(last.input_json,'$.revisionId')=s.active_revision_id
                  ORDER BY last.rowid DESC LIMIT 1
              ) AND json_extract(j.input_json,'$.replacesRevisionId')=k.source_revision_id
                AND COALESCE(json_extract(j.result_json,'$.complete'),0)=0
          ))"""


def concept_hierarchy(store, notebook_id, anchors=None):
    concept_sources = defaultdict(list)
    for row in store.all(f"""
        SELECT cc.concept_id,s.id AS source_id,k.source_revision_id,MIN(k.source_start+e.start_cp) AS position
        FROM concept_contents cc
        JOIN concepts c ON c.id=cc.concept_id AND c.notebook_id=cc.notebook_id AND c.status='active'
        JOIN concept_content_evidence m ON m.content_id=cc.id AND m.notebook_id=cc.notebook_id
        JOIN evidence e ON e.id=m.evidence_id AND e.notebook_id=m.notebook_id
        JOIN chunks k ON k.id=e.chunk_id AND k.notebook_id=e.notebook_id
        JOIN source_revisions revision ON revision.id=k.source_revision_id
        JOIN sources s ON s.id=revision.source_id AND s.notebook_id=k.notebook_id
        WHERE cc.notebook_id=? AND cc.review_status<>'rejected' AND e.review_status<>'rejected' AND s.status='ready'
          AND ((cc.review_status='accepted' AND e.review_status='accepted') OR
              (e.match_status='exact' AND EXISTS (SELECT 1 FROM study_content x WHERE x.content_id=cc.id)))
          AND {VISIBLE_REVISION}
        GROUP BY cc.concept_id,s.id,k.source_revision_id
        ORDER BY s.title,s.id,revision.ordinal DESC
    """, notebook_id):
        sources = concept_sources[row["concept_id"]]
        if not sources or sources[-1] != row["source_id"]:
            sources.append(row["source_id"])
            if anchors is not None:
                anchors[row["concept_id"], row["source_id"]] = (row["source_revision_id"], row["position"])

    relations = store.all(f"""
        SELECT r.id,r.from_concept_id,r.to_concept_id,COALESCE(MAX(sr.type),MAX(sc.type),r.type) AS type,r.labels_json,
        MAX(CASE WHEN c.origin<>'inferred' AND c.review_status='accepted' THEN 3
            WHEN sc.structural=1 THEN 3
            WHEN c.origin<>'inferred' THEN 2 ELSE 1 END) AS strength,
        MAX(CASE WHEN sc.claim_id IS NOT NULL AND EXISTS (
            SELECT 1 FROM relation_claim_evidence e WHERE e.claim_id=c.id
        ) THEN 1 ELSE 0 END) AS anchored
        FROM relations r JOIN relation_claims c ON c.relation_id=r.id AND c.notebook_id=r.notebook_id
        LEFT JOIN study_claims sc ON sc.claim_id=c.id
        LEFT JOIN semantic_relations sr ON sr.claim_id=c.id
        JOIN concepts f ON f.id=r.from_concept_id AND f.notebook_id=r.notebook_id AND f.status='active'
        JOIN concepts t ON t.id=r.to_concept_id AND t.notebook_id=r.notebook_id AND t.status='active'
        WHERE r.notebook_id=? AND c.review_status<>'rejected'
          AND (sc.claim_id IS NULL OR c.origin='user' OR EXISTS (
              SELECT 1 FROM chunks k JOIN source_revisions rev ON rev.id=k.source_revision_id
              JOIN sources s ON s.id=rev.source_id AND s.notebook_id=r.notebook_id
              WHERE k.id=sc.chunk_id AND s.status='ready' AND {VISIBLE_REVISION}
          ))
        GROUP BY r.id ORDER BY strength DESC,r.id
    """, notebook_id)
    concept_parents = {}
    for row in relations:
        parent, child = row["from_concept_id"], row["to_concept_id"]
        if row["type"] != "includes" or child in concept_parents:
            continue
        if row["strength"] != 3 and not (row["anchored"] and set(concept_sources[parent]).intersection(concept_sources[child])):
            continue
        ancestor = parent
        while ancestor in concept_parents and ancestor != child:
            ancestor = concept_parents[ancestor]
        if ancestor != child:
            concept_parents[child] = parent
    return concept_sources, concept_parents, relations


def reading_groups(store, identifiers, nodes, anchors, concept_sources, focus, lang):
    """Partition peers by their first eligible citation. Never create stored topics or relations."""
    from .study_extraction import structure

    outlines = {}
    buckets = defaultdict(list)
    for identifier in identifiers:
        sources = concept_sources.get(identifier, [])
        source = focus if focus in sources else next(iter(sources), None)
        if not source:
            buckets["", "", -1, ""].append((nodes[identifier]["label"].casefold(), identifier))
            continue
        revision, offset = anchors[identifier, source]
        if revision not in outlines:
            row = store.one("SELECT text FROM source_texts WHERE revision_id=?", revision)
            headings = structure(row["text"])[0] if row else []
            outlines[revision] = ([h["start"] for h in headings], headings)
        starts, headings = outlines[revision]
        index = bisect_right(starts, offset) - 1
        label = headings[index]["fullName"] if index >= 0 else ""
        buckets[nodes[source]["label"], revision, index, label].append((offset, identifier))

    sections = []
    multiple = len(outlines) > 1
    for (title, _, _, heading), entries in sorted(buckets.items()):
        label = f"{heading} · {title}" if heading and multiple else heading or title
        sections.append((label, [key for _, key in sorted(entries)]))
    # Keep very wide outlines and unstructured material navigable within the API node limit.
    size = min(180, max(24, isqrt(len(identifiers))))
    if sum(ceil(len(members) / (180 if label else size)) for label, members in sections) > 180 or (
            len(sections) == 1 and len(identifiers) > size):
        sections = [("", [key for _, members in sections for key in members])]
    groups = {}
    for label, members in sections:
        batch = ceil(len(members) / ceil(len(members) / (180 if label else size)))
        for start in range(0, len(members), batch):
            part = members[start:start + batch]
            title = label
            if not label:
                prefix = "Mục" if lang == "vi" else "Items"
                title = f"{prefix} {start + 1}–{start + len(part)} · {nodes[part[0]]['label']}"
            elif len(members) > batch:
                title = f"{title} · {start // batch + 1}/{ceil(len(members) / batch)}"
            token = "section:" + sha256((focus + "/" + part[0]).encode()).hexdigest()[:24]
            groups[token] = (title, part)
    return groups


def project(store, notebook_id, kind, focus, lang, depth_mode, hops=None, browse=None, hide_drafts=False):
    notebook = store.notebook(notebook_id)
    topics = store.all("SELECT id,name,parent_id FROM topics WHERE notebook_id=? AND status='active' ORDER BY name,id",
                       notebook_id)
    notes = store.all("""
        SELECT c.id,c.names_json, EXISTS (
            SELECT 1 FROM study_content sc JOIN concept_contents cc ON cc.id=sc.content_id
            WHERE cc.id=c.preferred_content_id AND cc.origin='extracted' AND cc.review_status='pending'
        ) AS draft FROM concepts c WHERE c.notebook_id=? AND c.status='active' ORDER BY c.id
    """, notebook_id)
    sources = store.all("SELECT id,title FROM sources WHERE notebook_id=? AND status='ready' ORDER BY title,id",
                        notebook_id)
    placements = defaultdict(list)
    for row in store.all("""
        SELECT tc.concept_id,tc.topic_id FROM topic_concepts tc
        JOIN topics t ON t.notebook_id=tc.notebook_id AND t.id=tc.topic_id AND t.status='active'
        JOIN concepts c ON c.notebook_id=tc.notebook_id AND c.id=tc.concept_id AND c.status='active'
        WHERE tc.notebook_id=? ORDER BY t.name,t.id
    """, notebook_id):
        placements[row["concept_id"]].append(row["topic_id"])
    topic_ids = {row["id"] for row in topics}
    parents = {
        row["id"]: row["parent_id"] if row["parent_id"] in topic_ids else "notebook"
        for row in topics
    }
    source_topics = defaultdict(list)
    for row in store.all("""SELECT ts.source_id,ts.topic_id FROM topic_sources ts
                           JOIN topics t ON t.id=ts.topic_id AND t.notebook_id=ts.notebook_id
                           WHERE ts.notebook_id=? AND t.status='active' ORDER BY t.name,t.id""", notebook_id):
        source_topics[row["source_id"]].append(row["topic_id"])
    for row in sources:
        memberships = source_topics[row["id"]]
        parents[row["id"]] = focus if kind == "topic" and focus in memberships else (
            memberships[0] if memberships else "unfiled" if kind == "unfiled" else "notebook"
        )
    anchors = {}
    concept_sources, concept_parents, relations = concept_hierarchy(store, notebook_id, anchors)
    note_ids = {row["id"] for row in notes}
    source_roots = defaultdict(list)

    memberships = {}
    for row in notes:
        child = row["id"]
        parent = concept_parents.get(child)
        for source in concept_sources[child]:
            if not parent or source not in concept_sources[parent]:
                source_roots[source].append(child)
        containers = placements.get(child) or list(dict.fromkeys(
            parents[source] for source in concept_sources[child]
        )) or ["unfiled"]
        memberships[child] = [parent] if parent else containers
        if kind == "topic" and focus in placements.get(child, ()) and focus not in memberships[child]:
            memberships[child].append(focus)
        parents[child] = focus if kind == "topic" and focus in memberships[child] else memberships[child][0]
    for row in sources:
        source = row["id"]
        memberships[source] = [] if source in source_roots else [parents[source]]

    def cluster(node):
        seen = {node}
        while parents.get(node) and parents[node] != "notebook" and parents[node] not in seen:
            node = parents[node]
            seen.add(node)
        return node

    counts = Counter(parents[node_id] for node_id in topic_ids)
    counts.update(parent for containers in memberships.values() for parent in containers)
    unfiled_count = counts["unfiled"]

    def node(node_id, node_kind, label, parent, cluster_id, count):
        return {"id": node_id, "kind": node_kind, "label": label,
                "parentId": parent, "clusterId": cluster_id, "count": count}

    nodes = {"notebook": node("notebook", "notebook", notebook["name"], None, "notebook",
                              counts["notebook"] + bool(unfiled_count))}
    if unfiled_count:
        nodes["unfiled"] = node("unfiled", "unfiled", "Unfiled" if lang == "en" else "Chưa phân loại",
                                "notebook", "unfiled", unfiled_count)
    for row in topics:
        node_id = row["id"]
        nodes[node_id] = node(node_id, "topic", row["name"], parents[node_id], cluster(node_id), counts[node_id])
    for row in sources:
        node_id = row["id"]
        label = row["title"]
        if label.lower().endswith(".pdf"):
            label = label[:-4].replace("_", " ")
        nodes[node_id] = node(node_id, "source", label, parents[node_id], cluster(node_id), len(source_roots.get(node_id, ())))
    for row in notes:
        node_id = row["id"]
        nodes[node_id] = node(node_id, "concept", localized(row["names_json"], lang), parents[node_id], cluster(node_id), counts[node_id])
        if row["draft"]:
            nodes[node_id]["draft"] = True

    focus_id = kind if kind in ("notebook", "unfiled") else focus
    require(focus_id in nodes and nodes[focus_id]["kind"] == kind, 404,
            "NOT_FOUND", "Graph item not found in this notebook.")
    connections = [{
        "id": f"relation:{row['id']}", "kind": "relation", "relationId": row["id"],
        "from": row["from_concept_id"], "to": row["to_concept_id"],
        "label": localized(row["labels_json"], lang) or row["type"],
        "directed": row["type"] not in ("alternative", "related", "compares_with"),
        "relationType": row["type"],
        "tone": {3: "accepted", 2: "pending", 1: "inferred"}[row["strength"]],
    } for row in relations]
    seen_suggestions = set()
    for row in store.all("SELECT DISTINCT from_id,to_id FROM analysis_links WHERE notebook_id=? ORDER BY from_id,to_id",
                         notebook_id):
        start, end = sorted(row)
        if (start, end) not in seen_suggestions and start in nodes and end in nodes:
            seen_suggestions.add((start, end))
            connections.append({"id": f"suggestion:{start}:{end}", "kind": "suggestion", "from": start, "to": end})

    by_parent = defaultdict(list)
    for child, value in nodes.items():
        for parent in memberships.get(child, [value["parentId"]]):
            if parent:
                by_parent[parent].append(child)
    if kind == "source":
        ordered = store.one("SELECT nodes_json FROM semantic_sources WHERE source_id=?", focus_id)
        order = {item["id"]: i for i, item in enumerate(json.loads(ordered[0]).values())} if ordered else {}
        by_parent[focus_id] = sorted(source_roots.get(focus_id, []), key=lambda identifier: order.get(identifier, len(order)))
        for children in by_parent.values():
            children.sort(key=lambda identifier: order.get(identifier, len(order)))
    group_members = {}
    topic_reviews = []
    if kind == "topic":
        topic_links = semantic_topics.links(store, notebook_id, focus_id)
        for members in semantic_topics.components((row["first_id"], row["second_id"]) for row in topic_links
                                                  if row["state"] == "accepted"):
            identifier = f"equivalent:{members[0]}"
            group_members[identifier] = members
            nodes[identifier] = node(identifier, "ideaGroup", nodes[members[0]]["label"], focus_id, focus_id, len(members))
            by_parent[focus_id].append(identifier)
            by_parent[identifier] = members
            for member in members:
                for parent_id in memberships[member]:
                    if member in by_parent[parent_id] and parent_id != identifier:
                        by_parent[parent_id].remove(member)
                memberships[member] = [identifier]
                nodes[member].update(parentId=identifier, clusterId=identifier)
        topic_reviews = [{"firstId": row["first_id"], "secondId": row["second_id"], "state": row["state"],
                          "firstLabel": localized(row["first_name"], lang), "secondLabel": localized(row["second_name"], lang)}
                         for row in topic_links if row["state"] in ("suggested", "accepted", "needs_review")]
    depths = {focus_id: 0}
    queue = [focus_id]
    neighbors = defaultdict(set)
    if hops is not None:
        for edge in connections:
            if edge["kind"] == "relation":
                neighbors[edge["from"]].add(edge["to"])
                neighbors[edge["to"]].add(edge["from"])
    for parent in queue:
        if hops is not None and depths[parent] >= hops:
            continue
        children = sorted(neighbors[parent]) if hops is not None else by_parent[parent]
        for child in children:
            if kind == "source" and focus_id not in concept_sources[child]:
                continue
            if child not in depths:
                depths[child] = depths[parent] + 1
                queue.append(child)

    if depth_mode == "all" or hops is not None:
        planned = dict.fromkeys(depths)
    else:
        limit = 1 if kind == "source" else 2
        planned = dict.fromkeys(node_id for node_id, depth in depths.items() if depth <= limit and not (
            kind in ("notebook", "topic") and nodes[node_id]["kind"] == "concept"
            and nodes[node_id]["parentId"] in note_ids
        ))

    hidden_descendants = len(depths) - len(planned)
    if kind == "source" and source_roots.get(focus_id) and not browse:
        planned.pop(focus_id, None)

    navigation = {}
    if browse:
        if hide_drafts:
            planned = {key: None for key in planned if key == focus_id or not nodes[key].get("draft")}
        direct = [key for key in planned if depths[key] == 1]
        loose = [key for key in direct if nodes[key]["kind"] == "concept" and not nodes[key]["count"]]
        if kind == "source":
            for key in direct:
                memberships[key] = [focus_id]
                nodes[key]["parentId"] = focus_id
        wide = len(direct) > 180
        if wide or (len(loose) > 12 and hops is None):
            if wide and len(loose) < 13:
                loose = direct
            groups = reading_groups(store, loose, nodes, anchors, concept_sources, focus_id, lang)
            if len(direct) - len(loose) + len(groups) > 199:
                loose = direct
                groups = reading_groups(store, loose, nodes, anchors, concept_sources, focus_id, lang)
            if browse in groups:
                label, members = groups[browse]
                navigation = {"sectionLabel": label}
                planned = dict.fromkeys([focus_id, *members])
            elif (len(groups) > 1 or wide) and len(groups) < len(loose):
                navigation = {"scopeNodes": len(planned)}
                if loose == direct:
                    # Revisit descendants through their real parent, never as orphaned peers.
                    planned = {focus_id: None}
                else:
                    for key in loose:
                        planned.pop(key)
                for token, (label, members) in groups.items():
                    nodes[token] = node(token, "section", label, focus_id, token, len(members))
                    nodes[token]["examples"] = [nodes[key]["label"] for key in members[:3]]
                    depths[token] = 1
                planned = dict.fromkeys([focus_id, *(key for key in planned if depths[key] == 1), *groups, *planned])
            else:
                planned = dict.fromkeys([focus_id, *(key for _, members in groups.values() for key in members), *planned])

    relation_pairs = {(edge["from"], edge["to"]) for edge in connections if edge["kind"] == "relation"}
    hierarchy = []
    for node_id in planned:
        value = nodes[node_id]
        for parent in memberships.get(node_id, [value["parentId"]]):
            if parent in planned and (parent, node_id) not in relation_pairs:
                hierarchy.append({"id": f"hierarchy:{parent}:{node_id}", "kind": "hierarchy", "from": parent, "to": node_id})
    edges = hierarchy + [edge for edge in connections if edge["from"] in planned and edge["to"] in planned]
    visible = dict.fromkeys(list(planned)[:200])
    result = {
        **navigation,
        "graphRevision": notebook["graphRevision"], "notebookRevision": notebook["revision"], "focusId": focus_id,
        "totalNodes": len(planned), "totalEdges": len(edges),
        "nodes": [{**nodes[node_id], "depth": depths[node_id]} for node_id in visible],
        "edges": [edge for edge in edges if edge["from"] in visible and edge["to"] in visible][:800],
    }
    parent = nodes.get(parents.get(focus_id, "notebook") if kind != "notebook" else None)
    if parent:
        result["parent"] = {name: parent[name] for name in ("id", "kind", "label")}
    if hidden_descendants:
        result["hiddenDescendants"] = hidden_descendants
    if group_members:
        result["ideaGroups"] = {key: members for key, members in group_members.items() if key in visible}
    if topic_reviews:
        result["groupReviews"] = topic_reviews[:100]
    return result
