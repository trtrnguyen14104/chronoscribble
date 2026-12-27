"""Validation, abstention and ranking policy shared by semantic decision consumers."""

JEV_THRESHOLDS = {"content": 0.75, "boundary": 0.70, "identity": 0.85, "relation": 0.80}
PROTOCOL_ERRORS = {"missing", "invalid"}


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


def assess(engine, answers, key, question):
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
        record = {"choice": label, "probabilities": answers[key]["probabilities"]}
        if label != "uncertain" and score < JEV_THRESHOLDS[key.split(":")[0]]:
            return {**record, "status": "low_confidence"}
    else:
        label = answers[key]
        if not isinstance(label, str) or label not in criteria:
            return {"status": "invalid"}
        record = {"choice": label}
    return {**record, "status": "uncertain" if label == "uncertain" else "accepted"}


def accepted(record):
    return record["choice"] if record.get("status") == "accepted" else "uncertain"


def confidence(record):
    if record.get("status") != "accepted":
        return 0
    return record.get("probabilities", {}).get(record["choice"], 0)


def needs_retry(task, record):
    return (not record or record["status"] in PROTOCOL_ERRORS
            or (task == "content" and record["status"] != "accepted"))


def ranked(answers, scores, confidence_scores):
    return sorted(answers.items(), key=lambda item: (
        -confidence_scores.get(item[0], 0), -scores.get(item[0][:2], 0), item[0]))
