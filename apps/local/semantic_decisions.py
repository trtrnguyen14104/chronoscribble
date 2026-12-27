"""Source context and typed question templates for both engines."""
from itertools import pairwise

from . import semantic_units


CONTENT = {"content": "Substantive material, including actual questions integral to the topic.",
           "noise": "Interface text, greetings, invitations to continue, duplicated page furniture or boilerplate.",
           "uncertain": "Cannot tell from the evidence."}
BOUNDARY = {"same_topic": "The next unit continues the same subject at the current granularity.",
            "new_topic": "The next unit starts a distinct subject.", "uncertain": "Cannot tell."}
IDENTITY = {"same_idea": "The same assertion, sense, scope and polarity, possibly restated.",
            "different_idea": "Distinct assertions or actions, including a prerequisite and the step that requires it.",
            "uncertain": "Cannot tell."}
RELATION_KINDS = ("part_of", "prerequisite", "causes", "compares_with")
RELATIONS = {
    "part_of_forward": "The first idea is a constituent of the second.",
    "part_of_reverse": "The second idea is a constituent of the first.",
    "prerequisite_forward": "The first idea is necessary preparation for the second.",
    "prerequisite_reverse": "The second idea is necessary preparation for the first.",
    "causes_forward": "The first idea directly causes the second.",
    "causes_reverse": "The second idea directly causes the first.",
    "compares_with": "The source compares the two ideas on a shared criterion.",
    "no_relation": "This specific relation is not directly supported.", "uncertain": "Cannot tell.",
}
RELATION_CHOICES = {
    kind: {key: value for key, value in RELATIONS.items()
           if key in (kind, kind + "_forward", kind + "_reverse", "no_relation", "uncertain")}
    for kind in RELATION_KINDS
}
RULE_BOUNDARY = 0.92
LEXICAL_BOUNDARY = 0.20


def question(task, *ids):
    if task == "relation":
        first, second, kind = ids
        endpoints = (first, second)
        options = RELATION_CHOICES[kind]
    else:
        endpoints = ids
        options = {"content": CONTENT, "boundary": BOUNDARY, "identity": IDENTITY}[task]
    prompt = {"content": "Classify the designated unit in context. In tables, read row labels and values together. "
                         "A standalone code or status can be substantive if it identifies a meaningful fact.",
              "boundary": "Does the second unit continue the topic of the first?",
              "identity": "Do these units express the same main idea? Group a row key with its own defining value "
                          "when together they express one idea. Shared codes alone do not establish identity.",
              "relation": "Judge only the listed relation independently of other links. Choose its direction if applicable."}[task]
    label = f"{task}:{':'.join(ids)}"
    return label, {"type": "choice", "instructions": f"{prompt} In order: {', '.join(endpoints)}.", "criteria": options}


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
        for identifier in label.split(":")[1:3]:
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
                          **({"row": units[i]["row"]} if units[i].get("row") else {}),
                          **({"boundaryBefore": boundaries[(units[i - 1]["id"], units[i]["id"])]}
                             if i and (units[i - 1]["id"], units[i]["id"]) in boundaries else {})}
                         for i in sorted(indexes)]}
