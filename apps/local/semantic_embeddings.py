"""Revision-owned E5 vectors. Only inference and model file access run off the SQLite thread."""

import asyncio
import hashlib
from importlib.util import find_spec

from . import semantic_units
from .contracts import compact


async def cached_embeddings(store, units, revisions, root, current):
    if not units:
        return None
    version = await asyncio.to_thread(semantic_units.embedding_version, root)
    if not version or find_spec("usearch") is None:
        return None
    try:
        import numpy as np
    except ImportError:
        return None

    current()
    keys = [(revision, hashlib.sha256(unit["text"].encode()).hexdigest())
            for revision, unit in zip(revisions, units, strict=True)]
    unique = dict(zip(keys, units))
    rows = store.all("""
        SELECT e.revision_id,e.text_hash,e.vector FROM json_each(?) k
        JOIN semantic_embeddings e ON e.revision_id=json_extract(k.value,'$[0]')
            AND e.text_hash=json_extract(k.value,'$[1]') AND e.model_hash=?
    """, compact(list(unique)), version)
    vectors, hits = {}, set()
    for row in rows:
        vector = np.frombuffer(row["vector"], dtype="<f4")
        if vector.shape == (384,) and np.isfinite(vector).all() and abs(np.linalg.norm(vector) - 1) < 1e-4:
            vectors[row["text_hash"]] = vector
            hits.add((row["revision_id"], row["text_hash"]))
    missing = {digest: unit for (_, digest), unit in unique.items() if digest not in vectors}
    if missing:
        try:
            computed = await asyncio.to_thread(semantic_units.embed_units, list(missing.values()), root, version)
        except ImportError:
            return None
        current()
        if computed.shape[1] != 384 or not np.isfinite(computed).all():
            return None
        vectors.update(zip(missing, computed, strict=True))
    pending = unique.keys() - hits
    if pending:
        with store.transaction():
            current()
            # Another document in the topic may have been removed during inference.
            store.db.executemany("""
                INSERT OR REPLACE INTO semantic_embeddings(revision_id,text_hash,model_hash,vector)
                SELECT id,?,?,? FROM source_revisions WHERE id=?
            """, ((digest, version, vectors[digest].astype("<f4", copy=False).tobytes(), revision)
                  for revision, digest in pending))
    return np.ascontiguousarray([vectors[digest] for _, digest in keys], dtype=np.float32)
