"""Immutable source units and bounded candidates for semantic analysis."""

import hashlib
import re
import unicodedata
from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache
from itertools import pairwise

from .study_extraction import FRONT_MATTER, MARKDOWN, shorten, table_row


SENTENCE_END = re.compile(r'[.!?…]+(?:["”’»)]*)(?=\s|$)')
ABBREVIATION = re.compile(r"(?:\b(?:mr|mrs|ms|dr|prof|no|vs|tp|ths|ts|pgs|tr)|\b[A-Za-z])\.$", re.I)
MARKUP = re.compile(r"^\s*(?:(?:[-+*]|\d+[.)]|>)\s+)+")
WORDS = re.compile(r"[^\W_]+", re.UNICODE)
ENTITY = re.compile(r"(?<!\w)(?:[A-Z][A-Z0-9+#.]{1,}|\d+(?:[.,]\d+)?)(?!\w)")
BATCH_SIZE = 24
OVERLAP = 3
NEIGHBORS = 8


def sentences(text, start, end):
    cursor = start
    line = text[start:end]
    for boundary in SENTENCE_END.finditer(line):
        right = start + boundary.end()
        if ABBREVIATION.search(text[cursor:right]):
            continue
        yield cursor, right
        cursor = right
    if cursor < end:
        yield cursor, end


def source_spans(text, row_context=None):
    lines = [0, *(match.end() for match in re.finditer("\n", text))]
    if lines[-1] != len(text):
        lines.append(len(text))
    metadata = FRONT_MATTER.match(text)
    parsed = text if not metadata else re.sub(r"[^\n]", " ", metadata[0]) + text[metadata.end():]
    headings, blocks = {}, {}
    heading = ""
    tokens = MARKDOWN.parse(parsed)
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            for line in range(*token.map):
                headings[line] = tokens[index + 1].content
        elif token.type in ("table_open", "fence", "code_block"):
            blocks[token.map[0]] = (token.type, token.map[1])
    line = 0
    while line + 1 < len(lines):
        start, end = lines[line:line + 2]
        if line in headings:
            value = headings[line]
            # A heading consisting of a complete statement can itself convey an idea.
            if value.endswith((".", "!", "…")) and len(value.split()) >= 4:
                offset = text.find(value, start, end)
                if offset >= 0:
                    yield offset, offset + len(value), heading
            heading = value
        elif line in blocks:
            kind, stop = blocks[line]
            if kind == "table_open":
                labels = table_row(text[start:end], start)
                for row in range(line + 2, stop):
                    left, right = lines[row:row + 2]
                    cells = table_row(text[left:right], left)
                    summary = shorten(" · ".join(
                        f"{label['name']}: {shorten(cell['name'], 64)}"
                        for label, cell in zip(labels, cells) if cell["name"]
                    ), 220)
                    for col, cell in enumerate(cells[:len(labels)]):
                        caption = [heading, labels[col]["name"], cells[0]["name"] if col else ""]
                        if cell["name"]:
                            if row_context is not None:
                                row_context[cell["start"]] = summary
                            yield cell["start"], cell["end"], " / ".join(filter(None, caption))
            else:
                for row in range(line + (kind == "fence"), stop):
                    left, right = lines[row:row + 2]
                    if not re.match(r"^\s*(?:`{3,}|~{3,})\s*$", text[left:right]):
                        yield left, right, heading
            line = stop
            continue
        elif not metadata or start >= metadata.end():
            marker = MARKUP.match(text[start:end])
            for left, right in sentences(text, start + (marker.end() if marker else 0), end):
                yield left, right, heading
        line += 1


def source_units(text, chunks, *, outline=None):
    result, owner = [], 0
    rows = {}
    for start, end, context in source_spans(text, rows):
        row = rows.pop(start, None)
        start += len(text[start:end]) - len(text[start:end].lstrip())
        end = start + len(text[start:end].rstrip())
        if not any(char.isalnum() or unicodedata.category(char).startswith("S") for char in text[start:end]):
            continue
        while start < end:
            while owner + 1 < len(chunks) and chunks[owner + 1]["source_start"] <= start:
                owner += 1
            current = chunks[owner]
            stop = min(end, current["source_start"] + len(current["text"]), start + 600)
            if stop <= start:
                owner += 1
                if owner == len(chunks):
                    raise ValueError("A source range has no citation chunk.")
                start = chunks[owner]["source_start"]
                continue
            result.append({"id": f"u{start}", "start": start, "end": stop, "chunkId": current["id"],
                           "text": text[start:stop], "context": shorten(context, 160),
                           **({"row": row} if row else {})})
            start = stop
    if outline:
        apply_outline_context(text, result, outline["entries"])
    return result


def apply_outline_context(text, units, entries):
    """Only enrich uncovered passages. A tentative heading ends the previous scope."""
    pending = iter(entries)
    heading = next(pending, None)
    active = None
    for unit in units:
        while heading and heading["start"] <= unit["start"]:
            active = heading
            heading = next(pending, None)
        if (active and not active["needsReview"] and not unit["context"]
                and active["bodyStart"] <= unit["start"] < active["bodyEnd"]
                and active["chunkId"] == unit["chunkId"] and unit["start"] >= active["end"]):
            unit["context"] = shorten(text[active["start"]:active["end"]].strip(), 160)


def semantic_tokens(text):
    return {word.casefold() for word in WORDS.findall(text) if len(word) > 1}


def candidates(units, embeddings=None):
    pairs = set(pairwise(range(len(units))))
    buckets, lexical = defaultdict(list), defaultdict(list)
    for i, unit in enumerate(units):
        for token in sorted(semantic_tokens(unit["text"])):
            lexical[token].append(i)
        for entity in set(ENTITY.findall(unit["text"])):
            bucket = buckets[entity]
            pairs.update((j, i) for j in bucket[-NEIGHBORS:])
            bucket.append(i)
    scores = {}
    if embeddings is not None and units:
        from usearch.index import Index

        index = Index(ndim=embeddings.shape[1], metric="cos", dtype="f32")
        index.add(list(range(len(units))), embeddings, threads=1)
        matches = index.search(embeddings, min(NEIGHBORS + 1, len(units)), threads=1)
        for i in range(len(units)):
            for match in matches[i] if len(units) > 1 else matches:
                j = int(match.key)
                if i != j:
                    pair = tuple(sorted((i, j)))
                    scores[pair] = 1 - float(match.distance)
                    pairs.add(pair)
        scores.update({pair: float(embeddings[pair[0]] @ embeddings[pair[1]]) for pair in pairs})
    else:
        tokens = [semantic_tokens(unit["text"]) for unit in units]
        for i, words in enumerate(tokens):
            nearby = set()
            for word in words:
                occurrences = lexical[word]
                center = bisect_left(occurrences, i)
                start = max(0, min(center - 16, len(occurrences) - 32))
                nearby.update(occurrences[start:start + 32])
            nearby.discard(i)
            ranked = sorted(nearby, key=lambda j: (-len(words & tokens[j]), abs(i - j), j))[:NEIGHBORS]
            pairs.update(tuple(sorted((i, j))) for j in ranked)
        scores = {pair: len(tokens[i] & tokens[j]) / max(1, len(tokens[i] | tokens[j]))
                  for pair in pairs for i, j in [pair]}
    return sorted(pairs), scores


def cross_document_pairs(units, split, embeddings=None):
    pairs, scores = candidates(units, embeddings)
    minimum = 0.76 if embeddings is not None else 0.20
    return [(a, b) for a, b in pairs if a < split <= b and scores.get((a, b), 0) >= minimum]


@lru_cache(maxsize=4)
def file_digest(path, stamp):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def embedding_version(root):
    # Include preprocessing as well as the two files actually used for inference.
    digest = hashlib.sha256(b"e5:passage:truncate256:mean-mask:l2:f32:v1")
    for name in ("model.onnx", "tokenizer.json"):
        path = root / name
        if not path.is_file():
            return None
        stat = path.stat()
        stamp = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
        digest.update(file_digest(path, stamp).encode())
    return digest.hexdigest()


def local_embeddings(units, root):
    """Load a locally provisioned E5 ONNX bundle without contacting a model host."""
    version = embedding_version(root)
    if not version or not units:
        return None
    try:
        return embed_units(units, root, version)
    except ImportError:
        return None


def embed_units(units, root, version):
    import numpy as np

    if not units:
        return None
    tokenizer, session = embedding_model(root, version)
    results = []
    for start in range(0, len(units), 32):
        texts = ["passage: " + unit["text"] for unit in units[start:start + 32]]
        encoded = tokenizer.encode_batch(texts)
        available = {item.name for item in session.get_inputs()}
        mask = np.asarray([item.attention_mask for item in encoded], dtype=np.int64)
        values = {"input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64), "attention_mask": mask,
                  "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64)}
        output = session.run(["last_hidden_state"], {key: value for key, value in values.items() if key in available})[0]
        pooled = (output * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None]
        results.append(pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12))
    return np.ascontiguousarray(np.concatenate(results), dtype=np.float32)


@lru_cache(maxsize=1)
def embedding_model(root, version):
    from onnxruntime import InferenceSession
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()
    return tokenizer, InferenceSession(str(root / "model.onnx"), providers=["CPUExecutionProvider"])
