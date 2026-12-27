from collections import defaultdict

from .contracts import require


def components(pairs):
    adjacency = defaultdict(set)
    for first, second in pairs:
        adjacency[first].add(second)
        adjacency[second].add(first)
    visited = set()
    for first in sorted(adjacency):
        if first in visited:
            continue
        members = {first}
        stack = [first]
        while stack:
            discovered = adjacency[stack.pop()] - members
            stack.extend(discovered)
            members.update(discovered)
        visited.update(members)
        yield sorted(members)


def links(store, notebook, topic):
    return store.all("""WITH members AS (
        SELECT DISTINCT json_extract(n.value,'$.id') id
        FROM topic_sources ts JOIN semantic_sources ss ON ss.source_id=ts.source_id AND ss.notebook_id=ts.notebook_id,
        json_each(ss.nodes_json) n
        WHERE ts.notebook_id=? AND ts.topic_id=? AND json_extract(n.value,'$.kind')='idea'
    )
    SELECT l.first_id,l.second_id,l.state,a.names_json first_name,b.names_json second_name
    FROM semantic_topic_links l JOIN topics t ON t.id=l.topic_id AND t.notebook_id=? AND t.status='active'
    JOIN concepts a ON a.id=l.first_id AND a.notebook_id=t.notebook_id
    JOIN concepts b ON b.id=l.second_id AND b.notebook_id=t.notebook_id
    WHERE l.notebook_id=t.notebook_id AND l.topic_id=? AND (l.state='needs_review' OR (
        a.status='active' AND b.status='active' AND a.id IN members AND b.id IN members))
    ORDER BY l.first_id,l.second_id""", notebook, topic, notebook, topic)


def review(store, notebook, topic, first, second, accepted):
    pair = tuple(sorted((first, second)))
    entries = {(row["first_id"], row["second_id"]): row["state"] for row in links(store, notebook, topic)}
    previous = entries.get(pair)
    require(previous, 404, "NOT_FOUND", "Topic grouping suggestion not found.")
    if accepted:
        require(previous in ("suggested", "accepted", "dismissed"), 409, "INVALID_GROUPING",
                "Review a current same-idea suggestion.")
        proposed = [link for link, state in entries.items() if state == "accepted"] + [pair]
        group = set(next(group for group in components(proposed) if first in group))
        conflict = any(set(link) <= group and state in ("different", "needs_review") for link, state in entries.items())
        require(not conflict, 409, "INVALID_GROUPING", "A conflicting decision keeps these ideas separate.")
    state = "accepted" if accepted else "dismissed"
    if previous != state:
        store.run("UPDATE semantic_topic_links SET state=? WHERE notebook_id=? AND topic_id=? AND first_id=? AND second_id=?",
                  state, notebook, topic, *pair)
        store.touch(notebook, True)


def reconcile(store, notebook, topic):
    rows = links(store, notebook, topic)
    blocked = {(row["first_id"], row["second_id"]) for row in rows if row["state"] in ("different", "needs_review")}
    retained = []
    for row in rows:
        if row["state"] != "accepted":
            continue
        pair = row["first_id"], row["second_id"]
        group = set(next(members for members in components([*retained, pair]) if pair[0] in members))
        if any(a in group and b in group for a, b in blocked):
            store.run("""UPDATE semantic_topic_links SET state='needs_review'
                       WHERE notebook_id=? AND topic_id=? AND first_id=? AND second_id=?""", notebook, topic, *pair)
        else:
            retained.append(pair)
