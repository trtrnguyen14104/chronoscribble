"""Pure resolution of idea ownership, hierarchy, links and review matches."""

from collections import defaultdict
from heapq import heapify, heappop, heappush

from .contracts import compact
from .decision_policy import ranked
from .sources import sha256


WRITER_MEMBER_LIMIT = 8


def group_ideas(units, content, identity, scores, confidence_scores=None):
    """Reject a union if any judged cross-pair disagrees, including indirect chains."""
    owner = {unit: unit for unit in units if content.get(unit) == "content"}
    order = {unit: i for i, unit in enumerate(units)}
    groups = {unit: [unit] for unit in owner}
    blocked = defaultdict(set)
    for (a, b), label in identity.items():
        if label == "different_idea":
            blocked[a].add(b)
            blocked[b].add(a)
    for (a, b), label in ranked(identity, scores, confidence_scores or {}):
        if label != "same_idea" or a not in owner or b not in owner or owner[a] == owner[b]:
            continue
        first, second = sorted((owner[a], owner[b]), key=order.__getitem__)
        if any(blocked[member].intersection(groups[second]) for member in groups[first]):
            continue
        members = groups.pop(second)
        groups[first].extend(members)
        owner.update(dict.fromkeys(members, first))
    return {leader: sorted(members, key=order.__getitem__) for leader, members in groups.items()}


def relation_candidates(groups, eligible, positions, scores):
    """Collapse unit pairs while preserving the best retrieval score per idea pair."""
    owner = {key: leader for leader, members in groups.items() for key in members}
    ranks = {}
    for a, b in eligible:
        if owner[a] == owner[b]:
            continue
        pair = tuple(sorted((owner[a], owner[b]), key=positions.__getitem__))
        ranks[pair] = max(ranks.get(pair, float("-inf")), scores[a, b])
    return ranks


def reaches(edges, source, target):
    visited, stack = set(), [source]
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node not in visited:
            visited.add(node)
            stack.extend(edges.get(node, ()))
    return False


def relationships(answers, groups, scores, confidence_scores=None):
    retained, seen, hierarchy_child = [], set(), set()
    acyclic = {"part_of": defaultdict(list), "prerequisite": defaultdict(list)}
    for candidate, label in ranked(answers, scores, confidence_scores or {}):
        a, b = candidate[:2]
        if a not in groups or b not in groups or label in ("no_relation", "uncertain"):
            continue
        kind = label.removesuffix("_forward").removesuffix("_reverse")
        if label.endswith("_reverse"):
            a, b = b, a
        if kind == "compares_with":
            a, b = sorted((a, b))
        if (a, b, kind) in seen or (kind == "part_of" and a in hierarchy_child):
            continue
        if kind in acyclic:
            if reaches(acyclic[kind], b, a):
                continue
            acyclic[kind][a].append(b)
        if kind == "part_of":
            hierarchy_child.add(a)
        seen.add((a, b, kind))
        retained.append((a, b, kind))
    return retained


def prerequisite_order(nodes, edges):
    positions = {key: position for position, key in enumerate(nodes)}
    incoming = dict.fromkeys(nodes, 0)
    outgoing = defaultdict(list)
    for first, second, kind in edges:
        if kind == "prerequisite" and first in nodes and second in nodes:
            incoming[second] += 1
            outgoing[first].append(second)
    ready = [(positions[key], key) for key, count in incoming.items() if count == 0]
    heapify(ready)
    ordered = {}
    while ready:
        _, key = heappop(ready)
        ordered[key] = nodes[key]
        for next_key in outgoing[key]:
            incoming[next_key] -= 1
            if incoming[next_key] == 0:
                heappush(ready, (positions[next_key], next_key))
    return {**ordered, **{key: value for key, value in nodes.items() if key not in ordered}}


def lookup_matches(before, after, same_revision):
    """Only replay review when an old node has one exact, unique ownership match."""
    by_units = defaultdict(list)
    key = "ranges" if same_revision else "signatures"
    for new_id, item in after.items():
        if item["kind"] == "idea":
            by_units[compact(item[key])].append(new_id)
    counts = defaultdict(int)
    for item in before.values():
        counts[compact(item[key])] += 1
    return {old_id: matches[0] for old_id, item in before.items()
            if item["kind"] == "idea" and counts[compact(item[key])] == 1
            and len(matches := by_units[compact(item[key])]) == 1}


def source_groups(units, groups, edges, boundaries):
    region, regions = None, defaultdict(list)
    parented = {a for a, _, kind in edges if kind == "part_of"}
    for i, unit in enumerate(units):
        identifier = unit["id"]
        if i == 0 or boundaries.get((units[i - 1]["id"], identifier)) != "same_topic":
            region = identifier
        if identifier in groups and identifier not in parented:
            regions[region].append(identifier)
    return {f"g{start}": child_ids for start, child_ids in regions.items() if len(child_ids) > 1}


def draft_plan(analysis, by_id):
    definitions = {leader: {"members": members, "kind": "idea"} for leader, members in analysis["groups"].items()}
    edges = list(analysis["edges"])
    for parent, children in analysis["sections"].items():
        members = [member for child in children for member in definitions[child]["members"]]
        definitions[parent] = {"members": members, "kind": "group"}
        edges.extend((child, parent, "part_of") for child in children)
    # Write each summary alongside its first children. A partial run can then
    # publish anchored branches even if the writer stops later in the document.
    parents = {children[0]: parent for parent, children in analysis["sections"].items()}
    order = []
    for leader in analysis["groups"]:
        order.append(leader)
        if leader in parents:
            order.append(parents[leader])
    subjects = [{"id": leader, "role": definitions[leader]["kind"],
                 "excerpts": [{field: by_id[key][field] for field in ("text", "context", "row") if field in by_id[key]}
                              for key in definitions[leader]["members"][:WRITER_MEMBER_LIMIT]]}
                for leader in order]
    return definitions, edges, subjects


def publication_plan(before, same_revision, definitions, by_id, notes):
    def signature(key):
        return sha256(compact([by_id[key]["text"].strip(), by_id[key]["context"]]))

    planned = {key: {**item, "ranges": [[by_id[member]["start"], by_id[member]["end"]] for member in item["members"]],
                     "signatures": [signature(member) for member in item["members"]]}
               for key, item in definitions.items() if key in notes}
    matches = lookup_matches(before, planned, same_revision)
    by_new = {value: key for key, value in matches.items()}
    return planned, by_new


def publication_edges(now, edges):
    """Translate hierarchy direction only, retaining each independent link type."""
    prepared = []
    for a, b, kind in edges:
        if a not in now or b not in now:
            continue
        left, right = now[a], now[b]
        edge_type = kind
        if kind == "part_of":
            left, right, edge_type = right, left, "includes"
        prepared.append((left, right, edge_type))
    return prepared
