"""Validation, abstention and ranking policy shared by semantic decision consumers."""
from typing import Literal, NotRequired, TypedDict

POLICY_VERSION = 1

JEV_THRESHOLDS = {"content": 0.75, "boundary": 0.70, "identity": 0.85, "relation": 0.80}
PROTOCOL_ERRORS = {"missing", "invalid"}


class DecisionRecord(TypedDict):
    """Status refers only to the local decision policy, never to human review."""
    status: Literal["missing", "invalid", "uncertain", "low_confidence", "accepted"]
    choice: NotRequired[str]
    probabilities: NotRequired[dict[str, float]]
    selectedProbability: NotRequired[float]
    providerConfidence: NotRequired[float]
    threshold: NotRequired[float]
    batch: NotRequired[int]


def is_probability(value):
    return type(value) in (float, int) and 0 <= value <= 1


def choice(answers, identifier, criteria):
    answer = answers.get(identifier)
    if not isinstance(answer, dict):
        return None, 0
    selected, probabilities = answer.get("choice"), answer.get("probabilities")
    if (not isinstance(selected, str) or selected not in criteria or not isinstance(probabilities, dict)
            or probabilities.keys() != criteria.keys() or not all(map(is_probability, probabilities.values()))
            or abs(sum(probabilities.values()) - 1) > 0.01):
        return None, 0
    probability = probabilities[selected]
    if probability != max(probabilities.values()):
        return None, 0
    return selected, probability


def assess(engine, answers, key, question) -> DecisionRecord:
    """Keep valid distributions even when the classifier abstains."""
    if not isinstance(answers, dict):
        return {"status": "invalid"}
    if key not in answers:
        return {"status": "missing"}
    criteria = question["criteria"]
    if engine == "jev":
        label, score = choice(answers, key, criteria)
        if label is None:
            return {"status": "invalid"}
        threshold = JEV_THRESHOLDS[key.partition(":")[0]]
        record = {"choice": label, "probabilities": dict(answers[key]["probabilities"]),
                  "selectedProbability": score, "threshold": threshold}
        reported = answers[key].get("confidence")
        if is_probability(reported):
            record["providerConfidence"] = reported
        if label != "uncertain" and score < threshold:
            return {**record, "status": "low_confidence"}
    else:
        label = answers[key]
        if not isinstance(label, str) or label not in criteria:
            return {"status": "invalid"}
        record = {"choice": label}
    return {**record, "status": "uncertain" if label == "uncertain" else "accepted"}


def accepted(record):
    return record["choice"] if record.get("status") == "accepted" else "uncertain"


def ranking_probability(record):
    if record.get("status") != "accepted":
        return 0
    return record.get("probabilities", {}).get(record["choice"], 0)


# Compatibility for pre-PR04 callers. This has always been a ranking weight.
confidence = ranking_probability


def needs_retry(task, record):
    return (not record or record["status"] in PROTOCOL_ERRORS
            or (task == "content" and record["status"] != "accepted"))


def ranked(answers, scores, probabilities):
    return sorted(answers.items(), key=lambda item: (
        -probabilities.get(item[0], 0), -scores.get(item[0][:2], 0), item[0]))
