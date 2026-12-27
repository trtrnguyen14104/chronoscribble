"""Read only synthetic fixtures and optional local E5 files. Print aggregate JSON."""
import hashlib
import json
import platform
from collections import defaultdict
from itertools import combinations
import sqlite3
import sys
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.local import semantic_units as units, semantic_graph as graph, semantic_decisions as dec
from apps.local.semantic_analysis import decision_batches, DECISION_INPUT_BYTES
from apps.local.semantic_analysis import SEMANTIC_VERSION
from apps.local.contracts import compact
from apps.local.model_settings import DEFAULT_CLASSIFIER
from apps.local.migrations import LATEST
from tools.benchmark_semantic import GOLD, prepare
from apps.local.decision_policy import JEV_THRESHOLDS

SPEC = json.loads((ROOT/'tests/fixtures/spec/semantic-regression.json').read_text(encoding='utf8'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def ratio(a, b):
    return a/b if b else None


def metrics(n, pairs, same, relations):
    found = {tuple(sorted(p)) for p in pairs}
    possible = n*(n-1)//2
    gold = {tuple(sorted(p)) for p in same}
    hits = sum(any(tuple(sorted((a,b))) in found for a in left for b in right)
               for left, right in relations)
    return dict(candidate_hash=digest(sorted(found)), precision=None, possible=possible, selected=len(found), reduction=ratio(possible-len(found), possible),
                identity_total=len(gold), identity_hits=len(found & gold),
                identity_recall=ratio(len(found & gold), len(gold)),
                relation_total=len(relations), relation_hits=hits,
                relation_recall=ratio(hits, len(relations)))


def document(n):
    pool = SPEC['distractors']
    rows = [pool[i % len(pool)] + f' Item {i}.' for i in range(n)]
    rows[0], rows[-1] = 'Thời hạn phiên là một phút.', 'The session expires after sixty seconds.'
    rows[2], rows[-3] = 'A journal supports disaster recovery.', 'Recovery uses a journal.'
    rows[4], rows[-5] = 'Flooding disables the generator.', 'Máy phát điện ngừng hoạt động do ngập lụt.'
    rows[6], rows[-7] = 'A key is needed to open the vault.', 'Unlock the vault before reading the register.'
    same = [(0,n-1), (2,n-3)]
    relations = [([4],[n-5]), ([6],[n-7])]
    return [dict(id=str(i),text=t,context=f'Section {i//16}') for i,t in enumerate(rows)], same, relations


def localized(n, lang):
    rows, same, relations = document(n)
    vi = lang == 'vi'
    pool = (['CACHE ghi phản hồi.', 'CACHE xóa phản hồi.', 'Kho lưu bản sao.', 'Chỉ mục ghi thời tiết.']
            if vi else ['CACHE saves responses.', 'CACHE removes responses.', 'Backup retains copies.',
                        'An index tracks weather.'])
    for i, row in enumerate(rows):
        row.update(text=f'{pool[i%4]} {i}.', context=f'Phần {i//16}' if vi else f'Section {i//16}')
    probes = [('Phiên kéo dài một phút.', 'Phiên hết hạn sau sáu mươi giây.'),
              ('Nhật ký giúp phục hồi.', 'Phục hồi dựa vào nhật ký.'),
              ('Lũ làm hỏng máy phát điện.', 'Máy phát điện ngừng chạy.'),
              ('Phải có chìa khóa để mở két.', 'Mở két trước khi đọc sổ.')] if vi else [
              ('A session lasts one minute.', 'The session expires after sixty seconds.'),
              ('A journal supports disaster recovery.', 'Recovery uses a journal.'),
              ('Flooding disables the generator.', 'The generator stops running.'),
              ('A key is needed to open the vault.', 'Unlock the vault before reading the register.')]
    for i, (left, right) in enumerate(probes):
        rows[2*i]['text'], rows[-1-2*i]['text'] = left, right
    return rows, same, relations


def preserved(ranked, pair, original):
    value = ranked[pair]
    if isinstance(value, (float, int)):
        # A scalar can identify the original only if no endpoint changed.
        return int(pair in original and len(original) == 1)
    supplied = {(w["left"], w["right"]) for w in value["witnessPairs"]}
    return len(set(original) & supplied)


def probe(k, mode, reverse=False):
    # The strongest original pair is distant from both representatives.
    rows = [dict(id=str(i), text=f'Đoạn {i} ' + 'á'*220, context='') for i in range(64)]
    pos = {u['id']:i for i,u in enumerate(rows)}
    a, b = [str(30+i) for i in range(k)], [str(10+i) for i in range(k)]
    if reverse:
        # Both leaders precede their members, while the right member precedes the left.
        b = [str(25+i) for i in range(k)]
    else:
        a, b = b, a
    groups = {'0':['0']+a, '20':['20']+b}
    original = list(zip(a,b))
    eligible = [pair[::-1] if reverse else pair for pair in original]
    ranked = graph.relation_candidates(groups, eligible, pos, {p:1-i/10 for i,p in enumerate(eligible)})
    pair = next(iter(ranked))
    target, value = dec.question('relation', *pair, 'causes')
    questions = {target:value}
    if mode != 'isolated':
        for i in range(-1, 0) if mode == 'nearby' else range(0 if mode != 'limited' else -2, k):
            questions.update([dec.question('relation',str(30+i),str(10+i),'causes')])
    if mode == 'reordered':
        questions = dict(reversed(list(questions.items())))
    if mode == 'limited':
        for u in rows:
            u['text'] += '字'*2250 if u['id'] in ('30','10','0','20') else ''
    def state(q):
        return dec.excerpt_state(rows,pos,q,{})
    batches = list(decision_batches(questions,state))
    sent = next(q for q in batches if target in q)
    supplied = {x['id']:x['text'] for x in state(sent)['excerpts']}
    status = {}
    for key in a+b:
        status[key] = ('absent' if key not in supplied else
                       'complete' if supplied[key] == rows[pos[key]]['text'] else 'truncated')
    # Generation 5 stores just a scalar score. Never credit incidental visibility as lineage.
    lineage = preserved(ranked, pair, original)
    sizes = [len(compact(dict(state=state(q), questions=q)).encode('utf8')) for q in batches]
    # The score is keyed only by representative IDs. No member attribution exists.
    return dict(representatives=pair, oriented_main=original[0], retained=lineage, batches=len(batches),
                max_bytes=max(sizes), target_bytes=sizes[batches.index(sent)],
                status=status, main_complete=all(status[x]=='complete' for x in original[0]),
                completeness=ratio(list(status.values()).count('complete'),2*k),
                **{v:list(status.values()).count(v) for v in ('complete','absent','truncated')})


def context_metrics():
    result = []
    for k in (1,2,3,5):
        base = probe(k,'isolated')['status']
        for mode in ('isolated','shared','reordered','nearby','limited'):
            p = probe(k,mode)
            current = p.pop('status')
            p.update(mode=mode, witnesses=k, preservation=p['retained']/k, excerpts=2*k,
                     changed=sum(current[x]!=base[x] for x in base),
                     interference=ratio(sum(current[x]!=base[x] for x in base),len(base)))
            result.append(p)
    return result



def holdout():
    for case in json.loads(GOLD.read_bytes()):
        if case['split'] != 'holdout':
            continue
        _, rows, align = prepare(case)
        if len(align) != len(case['rows']):
            raise ValueError('Gold alignment changed. Review the parser before measuring retrieval.')
        groups = defaultdict(list)
        for i, row in enumerate(rows):
            label = case['rows'][align[row['id']]][1]
            if label is not None:
                groups[label].append(i)
        same = [p for group in groups.values() for p in combinations(group, 2)]
        edges = [(groups[a], groups[b]) for a, _, b in case['edges']]
        yield rows, same, edges


def evaluate(docs, root=None):
    counts = defaultdict(int)
    hashes, vectors = [], []
    for rows, same, edges in docs:
        vec = None
        if root is not None:
            import numpy as np
            vec = units.local_embeddings(rows, root)
            if vec is None or vec.shape != (len(rows), 384) or not np.isfinite(vec).all():
                raise RuntimeError('Local embedding missing or invalid. Refusing lexical fallback.')
            vectors.append(hashlib.sha256(vec.tobytes()).hexdigest())
        found, _ = units.candidates(rows, vec)
        # Long distance requires all gold witnesses to span at least 16 positions.
        far = [(a,b) for a,b in same if abs(a-b) >= 16]
        links = [(a,b) for a,b in edges if min(abs(i-j) for i in a for j in b) >= 16]
        for prefix, identities, relations in [('', same, edges), ('far_', far, links)]:
            m = metrics(len(rows), found, identities, relations)
            for key in ('identity_hits','identity_total','relation_hits','relation_total'):
                counts[prefix+key] += m[key]
        counts['possible'] += m['possible']
        counts['selected'] += m['selected']
        counts['units'] += len(rows)
        hashes.append(m['candidate_hash'])
    for task in ('identity','relation','far_identity','far_relation'):
        counts[task+'_recall'] = ratio(counts[task+'_hits'], counts[task+'_total'])
    counts['removed'] = counts['possible']-counts['selected']
    return dict(counts, documents=len(docs), reduction=ratio(counts['removed'],counts['possible']),
                candidate_hash=digest(hashes), vector_hash=digest(vectors) if vectors else None,
                precision=None, precision_reason='Incomplete pair labels')


def main():
    root = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'.chronoscribble-python/models/multilingual-e5-small'
    runtime = dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version, system=platform.system())
    for name in ('numpy','usearch','onnxruntime','tokenizers','markdown-it-py','pypdf','aiohttp','jsonschema'):
        try:
            runtime[name] = version(name)
        except PackageNotFoundError:
            runtime[name] = None
    version_id = units.embedding_version(root)
    available = version_id and all(runtime[k] for k in ('numpy','usearch','onnxruntime','tokenizers'))
    config = dict(pipeline=SEMANTIC_VERSION, migration=LATEST, classifier=DEFAULT_CLASSIFIER,
                  neighbors=units.NEIGHBORS, overlap=units.OVERLAP, prefix='passage:', tokens=256,
                  thresholds=JEV_THRESHOLDS, byte_limit=DECISION_INPUT_BYTES, embedding=version_id,
                  files={p: hashlib.sha256((root/p).read_bytes()).hexdigest()
                         for p in ('model.onnx','tokenizer.json') if (root/p).is_file()},
                  implementation={m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
                                  for m in (units, graph, dec)})
    sets = {'holdout': list(holdout())}
    sets.update({str(n): [document(n)] for n in SPEC['sizes']})
    for lang in ('vi','en'):
        for n in SPEC['sizes']:
            sets[f'{lang}-{n}'] = [localized(n, lang)]
    result = dict(runtime=runtime, config=config, config_hash=digest(config),
                  holdout_sha256=hashlib.sha256(GOLD.read_bytes()).hexdigest(),
                  corpus_hash=digest([SPEC, list(sets.values())[1:]]),
                  context=context_metrics(), model_interference=None, lexical={}, e5={} if available else 'UNAVAILABLE')
    for label, docs in sets.items():
        result['lexical'][label] = evaluate(docs)
        if available:
            result['e5'][label] = evaluate(docs, root)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
