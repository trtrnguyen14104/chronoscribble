"""Local token projections for a full semantic pass before model decisions exist."""

from itertools import pairwise
from math import ceil

from . import semantic_decisions as decisions, semantic_units
from .contracts import compact
from .semantic_analysis import (
    LOCAL_WRITING_BATCH, MODEL_BATCH, PROMPTS, WRITING_TOKENS_PER_ID, decision_batches, writing_batches,
)


def token_estimate(text):
    # A tokenizer-independent approximation for mixed Vietnamese, English and JSON.
    return ceil(len(text.encode()) / 3)


def estimate_pass(prefix, chunks, length, engine, output_tokens, local_writer):
    parsed = semantic_units.source_units(prefix, chunks)
    if not parsed:
        return None
    units = parsed[:2 * semantic_units.BATCH_SIZE]
    count = ceil(len(parsed) * length / len(prefix))
    positions = {unit["id"]: index for index, unit in enumerate(units)}
    ids = list(positions)
    pairs, _ = semantic_units.candidates(units)
    pair_ids = [(ids[i], ids[j]) for i, j in pairs]
    pair_count = max(count - 1, ceil(len(pairs) * count / len(units)))
    boundaries = dict.fromkeys(pairwise(ids), "same_topic")
    jev = engine == "jev"

    def project(task, examples, total):
        if not total:
            return 0
        size = semantic_units.BATCH_SIZE if jev or task == "content" else MODEL_BATCH
        sample = dict(decisions.question(task, *item) for item in examples[:size])

        def state(items):
            return decisions.excerpt_state(units, positions, items, boundaries)

        cost = 0
        for batch in decision_batches(sample, state):
            payload = {"state": state(batch), "questions": batch}
            cost += token_estimate(compact(payload))
            if not jev:
                cost += token_estimate(PROMPTS["decisions"])
        return ceil(cost * total / len(sample))

    # Assume each sampled unit survives as a separate idea and each pair reaches relations.
    if len(ids) == 1 and count > 1:
        return None
    subjects = [{"id": item["id"], "role": "idea", "excerpts": [
        {key: item[key] for key in ("text", "context", "row") if key in item}]} for item in units]
    limit = min(output_tokens, LOCAL_WRITING_BATCH * WRITING_TOKENS_PER_ID) if local_writer else output_tokens
    writer = sum(token_estimate(PROMPTS["writing"]) + token_estimate(compact(batch))
                 for batch in writing_batches(subjects, limit))
    relation_count = pair_count * len(decisions.RELATION_KINDS)
    relations = [(a, b, kind) for a, b in pair_ids[:semantic_units.BATCH_SIZE] for kind in decisions.RELATION_KINDS]
    stages = {
        "boundary": project("boundary", list(pairwise(ids)), count - 1) if jev else 0,
        "content": project("content", [(key,) for key in ids], count),
        "identity": project("identity", pair_ids, pair_count),
        "relation": project("relation", relations, relation_count),
        "writing": ceil(writer * count / len(units)),
    }
    return {"decisionEngine": engine, "inputByStage": stages, "inputTokens": sum(stages.values()),
            "outputTokens": count * min(output_tokens, WRITING_TOKENS_PER_ID)
                            + (0 if jev else 24 * (count + pair_count + relation_count))}
