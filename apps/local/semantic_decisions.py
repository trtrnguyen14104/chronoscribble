from collections import defaultdict
from heapq import heapify, heappop, heappush
from itertools import pairwise

from . import semantic_units


CONTENT = {"content": "Substantive material, including actual questions integral to the topic.",
           "noise": "Interface text, greetings, invitations to continue, duplicated page furniture or boilerplate.",
           "uncertain": "Cannot tell from the evidence."}
BOUNDARY = {"same_topic": "The next unit continues the same subject at the current granularity.",
            "new_topic": "The next unit starts a distinct subject.", "uncertain": "Cannot tell."}
IDENTITY = {"same_idea": "The same main idea and sense even when restated or further illustrated.",
            "different_idea": "Distinct ideas, senses, assertions or polarity.", "uncertain": "Cannot tell."}
RELATIONS = {
    "part_of_forward": "The first idea is a constituent of the second.",
    "part_of_reverse": "The second idea is a constituent of the first.",
    "prerequisite_forward": "The first idea is necessary preparation for the second.",
    "prerequisite_reverse": "The second idea is necessary preparation for the first.",
    "causes_forward": "The first idea directly causes the second.",
    "causes_reverse": "The second idea directly causes the first.",
    "compares_with": "The source compares the two ideas on a shared criterion.",
    "no_relation": "There is no direct supported relation.", "uncertain": "Cannot tell.",
}
RULE_BOUNDARY = 0.92
LEXICAL_BOUNDARY = 0.20
JEV_THRESHOLDS = {"content": 0.75, "boundary": 0.70, "identity": 0.85, "relation": 0.80}


def question(task, *ids):
    options = {"content": CONTENT, "boundary": BOUNDARY, "identity": IDENTITY, "relation": RELATIONS}[task]
    prompt = {"content": "Classify the designated unit in context.",
              "boundary": "Does the second unit continue the topic of the first?",
              "identity": "Do these units express the same main idea?",
              "relation": "Which directed relation is supported between these ideas?"}[task]
    label = f"{task}:{':'.join(ids)}"
    return label, {"type": "choice", "instructions": f"{prompt} In order: {', '.join(ids)}.", "criteria": options}


def rule_boundaries(units, scores, *, embedded, threshold=None):
    threshold = threshold if threshold is not None else RULE_BOUNDARY if embedded else LEXICAL_BOUNDARY
    return {
        (a["id"], b["id"]): ("new_topic" if a["context"] != b["context"] or scores.get((i, i + 1), 0) < threshold
                             else "same_topic")
        for i, (a, b) in enumerate(pairwise(units))
    }


def excerpt_state(units, positions, questions, boundaries):
    indexes, endpoints = set(), set()
    content_window = all(label.startswith("content:") for label in questions)
    for label in questions:
        for identifier in label.split(":")[1:]:
            index = positions[identifier]
            endpoints.add(index)
            if content_window:
                window = (index // semantic_units.BATCH_SIZE) * semantic_units.BATCH_SIZE
                indexes.update(range(max(0, window - semantic_units.OVERLAP),
                                     min(len(units), window + semantic_units.BATCH_SIZE)))
            else:
                indexes.update(range(max(0, index - semantic_units.OVERLAP),
                                     min(len(units), index + semantic_units.OVERLAP + 1)))
    return {"excerpts": [{"id": units[i]["id"], "text": units[i]["text"] if i in endpoints else units[i]["text"][:160],
                          "context": units[i]["context"],
                          **({"boundaryBefore": boundaries[(units[i - 1]["id"], units[i]["id"])]}
                             if i and (units[i - 1]["id"], units[i]["id"]) in boundaries else {})}
                         for i in sorted(indexes)]}


def group_ideas(units, content, identity, scores):
    """Reject a union if any judged cross-pair disagrees, including indirect chains."""
    owner = {unit: unit for unit in units if content.get(unit) == "content"}
    order = {unit: i for i, unit in enumerate(units)}
    groups = {unit: [unit] for unit in owner}
    blocked = defaultdict(set)
    for (a, b), label in identity.items():
        if label == "different_idea":
            blocked[a].add(b)
            blocked[b].add(a)
    for (a, b), label in sorted(identity.items(), key=lambda item: (-scores.get(item[0], 0), item[0])):
        if label != "same_idea" or a not in owner or b not in owner or owner[a] == owner[b]:
            continue
        first, second = sorted((owner[a], owner[b]), key=order.__getitem__)
        if any(blocked[member].intersection(groups[second]) for member in groups[first]):
            continue
        members = groups.pop(second)
        groups[first].extend(members)
        owner.update(dict.fromkeys(members, first))
    return {leader: sorted(members, key=order.__getitem__) for leader, members in groups.items()}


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


def relationships(answers, groups, scores):
    retained, seen, hierarchy_child = [], set(), set()
    acyclic = {"part_of": defaultdict(list), "prerequisite": defaultdict(list)}
    for (a, b), label in sorted(answers.items(), key=lambda item: (-scores.get(item[0], 0), item[0])):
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
