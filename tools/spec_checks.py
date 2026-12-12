"""Offline checks for this documentation bundle; no product or model execution.

Implements the JSON Schema keywords used by fixture contracts, not the complete
JSON Schema or OpenAPI standard. Use standards validators additionally in CI.
"""
from pathlib import Path
from datetime import datetime
from urllib.parse import unquote, urlparse
import json
import re
import sys
import uuid
import hashlib
import unicodedata
import sqlite3

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / 'docs/spec'
CONTRACTS = REPO / 'packages/contracts'
FIXTURES = REPO / 'tests/fixtures/spec'
checks = []
documents = {}

def result(name, ok, detail=''):
    checks.append({'check':name, 'passed':bool(ok), 'detail':detail})

def load(path):
    path = Path(path).resolve()
    if path not in documents:
        documents[path] = json.loads(path.read_text(encoding='utf-8'))
    return documents[path]

def resolve(reference, base):
    location, _, fragment = reference.partition('#')
    parsed = urlparse(location)
    if parsed.scheme:
        if parsed.hostname != 'specs.example.invalid':
            raise ValueError('Unexpected remote reference: '+reference)
        target = CONTRACTS / Path(parsed.path).name
    else:
        target = Path(base).parent / location if location else Path(base)
    target = target.resolve()
    if not target.is_relative_to(CONTRACTS):
        raise ValueError('Reference outside contracts: '+reference)
    node = load(target)
    if fragment:
        if not fragment.startswith('/'):
            raise ValueError('Only JSON pointers are used in this bundle: '+reference)
        for token in fragment[1:].split('/'):
            token = unquote(token).replace('~1','/').replace('~0','~')
            node = node[int(token)] if isinstance(node,list) else node[token]
    return node, target

def walk(value, path=''):
    yield path, value
    if isinstance(value, dict):
        for k,v in value.items(): yield from walk(v, path+'/'+str(k))
    elif isinstance(value, list):
        for k,v in enumerate(value): yield from walk(v, path+'/'+str(k))

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',',':'))

def validate(data, schema, base, path='$'):
    errors = []
    if schema is True: return errors
    if schema is False: return [path+': schema=false']
    if '$ref' in schema:
        resolved, newbase = resolve(schema['$ref'],base)
        errors += validate(data,resolved,newbase,path)
    if 'const' in schema and canonical(data)!=canonical(schema['const']): errors.append(path+': const')
    if 'enum' in schema and canonical(data) not in [canonical(x) for x in schema['enum']]: errors.append(path+': enum')
    for comb in ('allOf','anyOf','oneOf'):
        if comb in schema:
            outcomes = [validate(data,s,base,path) for s in schema[comb]]
            valid_count = sum(not x for x in outcomes)
            if comb=='allOf':
                for outcome in outcomes: errors += outcome
            elif comb=='anyOf' and not valid_count: errors.append(path+': anyOf')
            elif comb=='oneOf' and valid_count!=1: errors.append(path+': oneOf')
    if 'if' in schema:
        branch = schema.get('then') if not validate(data,schema['if'],base,path) else schema.get('else')
        if branch is not None: errors += validate(data,branch,base,path)
    typ = schema.get('type')
    types = {
        'object':isinstance(data,dict), 'array':isinstance(data,list), 'string':isinstance(data,str),
        'integer':isinstance(data,int) and not isinstance(data,bool),
        'number':isinstance(data,(int,float)) and not isinstance(data,bool),
        'boolean':isinstance(data,bool), 'null':data is None,
    }
    if typ is not None:
        allowed = typ if isinstance(typ,list) else [typ]
        if not any(types[t] for t in allowed): return errors+[path+': type']
    if isinstance(data,dict):
        properties=schema.get('properties',{})
        for key in schema.get('required',[]):
            if key not in data: errors.append(path+': missing '+key)
        if len(data)<schema.get('minProperties',0): errors.append(path+': minProperties')
        for key,value in data.items():
            if key in properties: errors += validate(value,properties[key],base,path+'.'+key)
            elif schema.get('additionalProperties') is False: errors.append(path+': extra '+key)
            elif isinstance(schema.get('additionalProperties'),dict):
                errors += validate(value,schema['additionalProperties'],base,path+'.'+key)
    if isinstance(data,list):
        if len(data)<schema.get('minItems',0): errors.append(path+': minItems')
        if 'maxItems' in schema and len(data)>schema['maxItems']: errors.append(path+': maxItems')
        if schema.get('uniqueItems') and len({canonical(x) for x in data})!=len(data): errors.append(path+': uniqueItems')
        if 'items' in schema:
            for i,value in enumerate(data): errors += validate(value,schema['items'],base,f'{path}[{i}]')
    if isinstance(data,str):
        if len(data)<schema.get('minLength',0): errors.append(path+': minLength')
        if 'maxLength' in schema and len(data)>schema['maxLength']: errors.append(path+': maxLength')
        if 'pattern' in schema and re.search(schema['pattern'],data) is None: errors.append(path+': pattern')
        fmt=schema.get('format')
        try:
            if fmt=='uuid': uuid.UUID(data)
            elif fmt=='date-time':
                if 'T' not in data: raise ValueError('Missing T')
                dt=datetime.fromisoformat(data.replace('Z','+00:00'))
                if dt.tzinfo is None: raise ValueError('Missing timezone')
            elif fmt=='uri' and not urlparse(data).scheme: raise ValueError('Missing scheme')
        except (ValueError,AttributeError): errors.append(path+': format '+str(fmt))
    if isinstance(data,(int,float)) and not isinstance(data,bool):
        if 'minimum' in schema and data<schema['minimum']: errors.append(path+': minimum')
        if 'maximum' in schema and data>schema['maximum']: errors.append(path+': maximum')
        if 'exclusiveMinimum' in schema and data<=schema['exclusiveMinimum']: errors.append(path+': exclusiveMinimum')
    return errors

def extraction_domain(ex):
    errors=[]
    ids=[c['localId'] for c in ex['concepts']]
    if len(ids)!=len(set(ids)): errors.append('duplicate localId')
    for c in ex['concepts']:
        if len(c['name'].split())>8: errors.append('concept name word budget')
    for r in ex['relations']:
        if r['fromLocalId'] not in ids or r['toLocalId'] not in ids: errors.append('dangling local endpoint')
        if r['fromLocalId']==r['toLocalId']: errors.append('self relation')
        if len(r['label'].split())>6: errors.append('relation label word budget')
    return errors

def graph_domain(g):
    errors=[]
    nb=g['notebook']['id']
    names=('sources','sourceRevisions','chunks','evidence','concepts','relations','topics','diagrams','diagramVersions')
    index={}
    for name in names:
        entries=g[name]
        index[name]={x['id']:x for x in entries}
        if len(index[name])!=len(entries): errors.append('duplicate IDs: '+name)
    def exists(name,key):
        if key not in index[name]: errors.append('missing '+name+': '+key); return False
        return True
    for name in ('sources','evidence','concepts','relations','topics','diagrams'):
        for item in g[name]:
            if item['notebookId']!=nb: errors.append('notebook boundary: '+name)
    for s in g['sources']:
        if s.get('activeRevisionId') and exists('sourceRevisions',s['activeRevisionId']):
            if index['sourceRevisions'][s['activeRevisionId']]['sourceId']!=s['id']: errors.append('active revision owner')
    for revision in g['sourceRevisions']: exists('sources',revision['sourceId'])
    for c in g['chunks']:
        exists('sourceRevisions',c['sourceRevisionId'])
        if unicodedata.normalize('NFC',c['text'])!=c['text']: errors.append('chunk not NFC')
        if hashlib.sha256(c['text'].encode('utf-8')).hexdigest()!=c['textHash']: errors.append('chunk hash mismatch')
        if c['sourceEnd']-c['sourceStart']!=len(c['text']): errors.append('source range mismatch')
    for e in g['evidence']:
        if exists('chunks',e['chunkId']):
            text=index['chunks'][e['chunkId']]['text']
            if not 0<=e['start']<e['end']<=len(text): errors.append('evidence range')
            elif text[e['start']:e['end']]!=e['quote']: errors.append('evidence quote mismatch')
    for c in g['concepts']:
        for sid in c['suggestedSourceIds']: exists('sources',sid)
        for eid in c['mentionEvidenceIds']: exists('evidence',eid)
        contents={x['id']:x for x in c['contents']}
        if len(contents)!=len(c['contents']): errors.append('duplicate content IDs')
        if c.get('preferredContentId') and c['preferredContentId'] not in contents: errors.append('preferred content missing')
        for content in c['contents']:
            for eid in content['evidenceIds']: exists('evidence',eid)
        if c['contentStatus']=='explained' and not any(x['contentStatus']=='explained' and x['reviewStatus']=='accepted' for x in c['contents']):
            errors.append('explained concept lacks accepted explanation')
        if c.get('mergedIntoConceptId'): exists('concepts',c['mergedIntoConceptId'])
    for r in g['relations']:
        exists('concepts',r['fromConceptId']); exists('concepts',r['toConceptId'])
        if r['fromConceptId']==r['toConceptId']: errors.append('canonical self-loop')
        for claim in r['claims']:
            for eid in claim['evidenceIds']:
                if exists('evidence',eid) and claim['origin']=='stated' and index['evidence'][eid]['matchStatus']=='failed': errors.append('stated evidence failed')
    for t in g['topics']:
        if t.get('parentId'): exists('topics',t['parentId'])
        for sid in t['sourceIds']: exists('sources',sid)
        for cid in t['conceptIds']: exists('concepts',cid)
        seen={t['id']}; current=t.get('parentId')
        while current and current in index['topics']:
            if current in seen: errors.append('topic parent cycle'); break
            seen.add(current); current=index['topics'][current].get('parentId')
    def scopecheck(scope,historical=False):
        if scope['kind']=='source':
            if not historical: exists('sources',scope['sourceId'])
        elif scope['kind']=='sources':
            for sid in scope['sourceIds']:
                if not historical: exists('sources',sid)
        elif scope['kind']=='topic':
            if not historical: exists('topics',scope['topicId'])
        else:
            for cid in scope['conceptIds']:
                if not historical: exists('concepts',cid)
            for rid in scope['relationIds']:
                if not historical and exists('relations',rid):
                    r=index['relations'][rid]
                    if not {r['fromConceptId'],r['toConceptId']} <= set(scope['conceptIds']): errors.append('selection endpoints omitted')
    for d in g['diagrams']:
        scopecheck(d['scope'],d['status'] in ('stale','missing_dependency','redacted'))
        if d.get('currentVersionId') and exists('diagramVersions',d['currentVersionId']):
            if index['diagramVersions'][d['currentVersionId']]['diagramId']!=d['id']: errors.append('diagram current version owner')
    for v in g['diagramVersions']:
        historic=v['inputGraphRevision']<g['notebook']['graphRevision'] or v['redacted']
        exists('diagrams',v['diagramId']); scopecheck(v['scopeSnapshot'],historic)
        for sid in v['sourceRevisionIds']: exists('sourceRevisions',sid)
        scene=v['scene']; nodeindex={n['id']:n for n in scene['nodes']}
        if len(nodeindex)!=len(scene['nodes']): errors.append('duplicate presentation IDs')
        if len({e['id'] for e in scene['edges']})!=len(scene['edges']): errors.append('duplicate scene edge IDs')
        for n in scene['nodes']:
            if n['kind']=='concept' and not historic: exists('concepts',n['conceptId'])
            if n.get('groupId') and (n['groupId'] not in nodeindex or nodeindex[n['groupId']]['kind']!='group'): errors.append('invalid presentation group')
            for eid in n.get('evidenceIds',[]): exists('evidence',eid)
        for e in scene['edges']:
            if e['fromNodeId'] not in nodeindex or e['toNodeId'] not in nodeindex: errors.append('scene edge endpoint'); continue
            for eid in e['evidenceIds']: exists('evidence',eid)
            if e['kind']=='relation' and not historic and exists('relations',e['relationId']):
                r=index['relations'][e['relationId']]
                pair=(nodeindex[e['fromNodeId']].get('conceptId'),nodeindex[e['toNodeId']].get('conceptId'))
                expected=(r['fromConceptId'],r['toConceptId'])
                if pair!=expected and not (r['type']=='alternative' and pair==expected[::-1]): errors.append('scene direction mismatch')
    return errors

def check_sql():
    db=sqlite3.connect(':memory:')
    try:
        db.executescript((CONTRACTS/'storage-v2.sql').read_text(encoding='utf-8'))
        result('sqlite_schema_create',True)
        g=load(FIXTURES/'graph-mqtt.valid.json'); n=g['notebook']; s=g['sources'][0]
        sr=g['sourceRevisions'][0]; ch=g['chunks'][0]; ev=g['evidence'][0]
        db.execute('BEGIN')
        db.execute('INSERT INTO notebooks VALUES (?,?,?,?,?,?,?)',(n['id'],n['name'],n['graphRevision'],n['revision'],n['createdAt'],n['updatedAt'],canonical(n['automation'])))
        db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?)',(s['id'],n['id'],s['title'],s['kind'],s['addedBy'],s['status'],s['sourceLang'],None,s['activeRevisionId'],s['revision'],s['addedAt']))
        db.execute('INSERT INTO source_revisions VALUES (?,?,?,?,?,?,?,?,?,?)',(sr['id'],n['id'],sr['sourceId'],sr['ordinal'],sr['contentHash'],None,sr['parserVersion'],sr['mediaType'],sr['byteSize'],sr['createdAt']))
        db.execute('INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?)',(ch['id'],n['id'],sr['id'],ch['index'],ch['text'],ch['textHash'],ch['sourceStart'],ch['sourceEnd'],canonical(ch['locator'])))
        db.execute('INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?,?)',(ev['id'],n['id'],ch['id'],ev['start'],ev['end'],ev['quote'],ev['matchStatus'],ev['reviewStatus'],ev['reviewer'],ev['reviewedAt'],ev['revision']))
        for c in g['concepts']:
            db.execute('INSERT INTO concepts VALUES (?,?,?,?,?,?,?,?,?)',(c['id'],n['id'],canonical(c['names']),c['contentStatus'],c['status'],None,c.get('preferredContentId'),c.get('userNote'),c['revision']))
            for content in c['contents']:
                db.execute('INSERT INTO concept_contents VALUES (?,?,?,?,?,?,?,?,?,?,?)',(content['id'],n['id'],c['id'],content['lang'],content['name'],content['summary'],content['contentStatus'],content['origin'],content['reviewStatus'],content.get('reviewer'),content.get('reviewedAt')))
        r=g['relations'][0]
        db.execute('INSERT INTO relations VALUES (?,?,?,?,?,?,?)',(r['id'],n['id'],r['fromConceptId'],r['toConceptId'],r['type'],canonical(r['labels']),r['revision']))
        db.commit()
        result('sqlite_fixture_core_transaction',not db.execute('PRAGMA foreign_key_check').fetchall())
        def rejected(name,sql,params):
            db.execute('SAVEPOINT negative_probe')
            failed=False
            try: db.execute(sql,params)
            except sqlite3.IntegrityError: failed=True
            finally:
                db.execute('ROLLBACK TO negative_probe'); db.execute('RELEASE negative_probe')
            result(name,failed)
        rejected('sqlite_self_loop_rejected','INSERT INTO relations VALUES (?,?,?,?,?,?,?)',
                 (str(uuid.uuid4()),n['id'],r['fromConceptId'],r['fromConceptId'],'uses','{"vi":"sử dụng"}',1))
        rejected('sqlite_fabricated_evidence_rejected','INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                 (str(uuid.uuid4()),n['id'],ch['id'],0,4,'fake','exact','pending',None,None,1))
        rejected('sqlite_evidence_anchor_immutable','UPDATE evidence SET quote=? WHERE id=?',('changed',ev['id']))
        other_n=str(uuid.uuid4()); other_c=str(uuid.uuid4())
        db.execute('INSERT INTO notebooks VALUES (?,?,?,?,?,?,?)',(other_n,'Other notebook',0,1,n['createdAt'],n['updatedAt'],canonical(n['automation'])))
        db.execute('INSERT INTO concepts VALUES (?,?,?,?,?,?,?,?,?)',(other_c,other_n,'{"en":"Other"}','mentioned_only','active',None,None,None,1)); db.commit()
        rejected('sqlite_cross_notebook_relation_rejected','INSERT INTO relations VALUES (?,?,?,?,?,?,?)',
                 (str(uuid.uuid4()),n['id'],r['fromConceptId'],other_c,'uses','{"en":"uses"}',1))
    except Exception as e:
        result('sqlite_execution',False,str(e))
    finally: db.close()

def run_checks():
    checks.clear()
    documents.clear()
    for path in sorted([*CONTRACTS.glob('*.json'), *FIXTURES.glob('*.json')]):
        if path.name in ('validation-report.json','manifest.json'): continue
        try: load(path); result('json:'+path.relative_to(REPO).as_posix(),True)
        except Exception as e: result('json:'+path.relative_to(REPO).as_posix(),False,str(e))
    refs=0
    for path,doc in list(documents.items()):
        for loc,node in walk(doc):
            if isinstance(node,dict) and '$ref' in node:
                refs+=1
                try: resolve(node['$ref'],path)
                except Exception as e: result('ref:'+path.relative_to(REPO).as_posix()+loc,False,str(e))
    result('all_refs_resolve',not any(x['check'].startswith('ref:') for x in checks),f'{refs} references')
    manifest=load(FIXTURES/'validation-cases.json')
    for case in manifest['cases']:
        data=load(FIXTURES/case['file']); schema=load(CONTRACTS/case['schema'])
        if 'schemaRef' in case: schema={'$ref':case['schemaRef']}
        errors=validate(data,schema,CONTRACTS/case['schema'])
        result('fixture_shape:'+case['file'],(not errors)==case['shapeValid'],'; '.join(errors[:8]))
        if case['shapeValid'] and case['schema']=='extraction.schema.json':
            dom=extraction_domain(data); result('fixture_extraction_domain:'+case['file'],not dom,'; '.join(dom))
        if 'domainValid' in case:
            dom=graph_domain(data); result('fixture_graph_domain:'+case['file'],(not dom)==case['domainValid'],'; '.join(dom[:8]))
    api=load(CONTRACTS/'openapi.json'); operationids=[]; operationcount=0
    for path,pathitem in api['paths'].items():
        expected=set(re.findall(r'\{([^}]+)\}',path))
        for method,operation in pathitem.items():
            if method not in ('get','post','put','patch','delete','head','options','trace'): continue
            operationcount+=1; oid=operation['operationId']; operationids.append(oid)
            params=[]
            for p in operation.get('parameters',[]):
                if '$ref' in p: p,_=resolve(p['$ref'],CONTRACTS/'openapi.json')
                params.append(p)
            actual={p['name'] for p in params if p['in']=='path' and p.get('required')}
            result('path_params:'+oid,actual==expected)
            result('responses:'+oid,bool(operation.get('responses')) and all('description' in (resolve(v['$ref'],CONTRACTS/'openapi.json')[0] if '$ref' in v else v) for v in operation['responses'].values()))
            if method in ('post','put','patch','delete') and operation.get('security')!=[]:
                result('csrf:'+oid,any(p['in']=='header' and p['name']=='X-CSRF-Token' and p.get('required') for p in params))
    result('unique_operation_ids',len(operationids)==len(set(operationids)),str(operationcount)+' operations')
    result('no_P2_P3_operations_in_MVP',not any(re.search(r'quiz|billing|payment|mcp',p,re.I) for p in api['paths']))
    quiz_api=load(CONTRACTS/'quiz.openapi.json'); future_count=0; future_ids=[]
    for route,pathitem in quiz_api['paths'].items():
        expected=set(re.findall(r'\{([^}]+)\}',route))
        for method,operation in pathitem.items():
            future_count+=1; future_ids.append(operation['operationId'])
            params=[resolve(p['$ref'],CONTRACTS/'quiz.openapi.json')[0] if '$ref' in p else p for p in operation.get('parameters',[])]
            actual={p['name'] for p in params if p['in']=='path' and p.get('required')}
            result('p2_path_params:'+operation['operationId'],actual==expected)
            if method in ('post','put','patch','delete'):
                result('p2_csrf:'+operation['operationId'],any(p['name']=='X-CSRF-Token' and p.get('required') for p in params))
    result('p2_unique_operation_ids',len(set(future_ids))==len(future_ids))
    result('p2_phase_is_explicit',quiz_api.get('x-release-phase')=='P2')
    tools=load(CONTRACTS/'mcp-tools.json')['tools']
    result('mcp_catalog_unique_names',len({t['name'] for t in tools})==len(tools))
    result('mcp_local_diagram_has_no_paid_side_effect',next(t for t in tools if t['name']=='create_diagram')['sideEffect']=='local_diagram_job_no_paid_request')
    markdown=sorted([*DOCS.rglob('*.md'), *FIXTURES.glob('*.md')])
    allmd='\n'.join(p.read_text(encoding='utf-8') for p in markdown)
    for path in markdown:
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            link=link.strip('<>').split('#',1)[0]
            if not link or urlparse(link).scheme: continue
            target=(path.parent/unquote(link)).resolve()
            result('link:'+path.relative_to(REPO).as_posix()+':'+link,target.exists() and target.is_relative_to(REPO))
    reqs=load(CONTRACTS/'requirements.json')['requirements']
    packages=load(CONTRACTS/'work-packages.json')['workPackages']; wp={p['id']:p for p in packages}
    tests=re.findall(r'\| (T-\d{2}) \|',(DOCS/'16-acceptance-testing.md').read_text(encoding='utf-8'))
    result('acceptance_test_catalog',bool(tests) and tests==[f'T-{i:02d}' for i in range(1, len(tests)+1)], f'{len(tests)} consecutive acceptance IDs')
    result('unique_requirement_ids',len({r['id'] for r in reqs})==len(reqs))
    for r in reqs:
        acceptance=[r['acceptanceTest'],*r.get('additionalAcceptanceTests',[])]
        result('trace:'+r['id'],r['workPackage'] in wp and all(t in tests for t in acceptance) and r['id'] in wp[r['workPackage']]['requirementIds'])
    active=set(); done=set()
    def visit(key):
        if key in active: raise ValueError('Work package cycle: '+key)
        if key in done: return
        active.add(key)
        for dep in wp[key]['dependencies']: visit(dep)
        active.remove(key); done.add(key)
    try:
        for k in wp: visit(k)
        result('work_package_DAG',True,str(len(wp))+' packages')
    except Exception as e: result('work_package_DAG',False,str(e))
    expected_docs=[f'{i:02d}-' for i in range(21)]
    result('document_inventory',all(any(p.name.startswith(prefix) for p in DOCS.glob('*.md')) for prefix in expected_docs))
    result('no_unfinished_placeholder_text',not re.search(r'\bTODO\b|\bTBD\b|implement here|rest of code|similar to above',allmd,re.I))
    check_sql()
    return {'bundleVersion':load(DOCS/'manifest.json')['bundleVersion'],
        'scope':'Offline documentation/contract checks and SQLite baseline DDL checks only; no model, application, visual QA, complete OpenAPI validator or complete JSON Schema validator was executed.',
        'summary':{'checks':len(checks),'passed':sum(x['passed'] for x in checks),'failed':sum(not x['passed'] for x in checks),
                   'requirements':len(reqs),'specifiedAcceptanceScenarios':len(tests),'apiOperations':operationcount,
                   'futureQuizApiOperations':future_count,'futureMcpTools':len(tools),
                   'workPackages':len(wp),'jsonReferences':refs},'results':list(checks)}

def main():
    summary=run_checks()
    print(json.dumps(summary['summary'],ensure_ascii=False))
    for check in summary['results']:
        if not check['passed']: print('FAIL',check['check'],check['detail'])
    return 0 if not summary['summary']['failed'] else 1

if __name__=='__main__':
    sys.exit(main())
