"""Validate the product specification and canonical contracts offline."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema_path import SchemaPath
from openapi_spec_validator import OpenAPIV31SpecValidator
from referencing import Registry, Resource
from spec_checks import graph_domain, run_checks

REPO = Path(__file__).resolve().parents[1]
BUNDLE = REPO / 'docs/spec'
CONTRACTS = REPO / 'packages/contracts'
FIXTURES = REPO / 'tests/fixtures/spec'
MANIFEST = BUNDLE / 'manifest.json'
SCHEMAS = (
    'backup-manifest.schema.json', 'domain.schema.json', 'extraction.schema.json',
    'integrations.schema.json', 'quiz.schema.json', 'study.schema.json',
)
APIS = ('openapi.json', 'quiz.openapi.json', 'study.openapi.json')
SENSITIVE = {
    'absolute path': re.compile(
        r'(?i)(?<![\w/])(?:[A-Z]:[/\\]|/Users/|/home/)'
        r"""|(?<![^\s"'=(])\\{2,4}[A-Z0-9][A-Z0-9.-]*[A-Z0-9]\\{1,2}[A-Z0-9_$]"""
    ),
    'email': re.compile(r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b'),
    'credential': re.compile(
        r'(?i)\b(?:sk[-_][A-Z0-9_-]{16,}|AIza[A-Z0-9_-]{30,}|'
        r'gh[pousr]_[A-Z0-9]{20,}|github_pat_[A-Z0-9_]{20,}|'
        r'xox[baprs]-[A-Z0-9-]{12,}|(?:AKIA|ASIA)[A-Z0-9]{16}|'
        r'eyJ[A-Z0-9_-]{8,}\.[A-Z0-9_-]{8,}\.[A-Z0-9_-]{8,})\b'
    ),
}


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def inventory():
    files = []
    for path in sorted(BUNDLE.rglob('*'), key=lambda p: p.as_posix()):
        if path.is_file() and path != MANIFEST:
            data = path.read_bytes()
            files.append({
                'path': path.relative_to(BUNDLE).as_posix(), 'bytes': len(data),
                'sha256': hashlib.sha256(data).hexdigest(),
            })
    return files


def sensitive_hits():
    for path in sorted([*BUNDLE.rglob('*'), *CONTRACTS.rglob('*'), *FIXTURES.glob('*')]):
        if path.is_file():
            for line_number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                for kind, pattern in SENSITIVE.items():
                    if pattern.search(line):
                        yield f'{path.relative_to(REPO).as_posix()}:{line_number} ({kind})'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--update-manifest', action='store_true', help='Refresh the docs/spec inventory')
    args = parser.parse_args()

    hits = list(sensitive_hits())
    if hits:
        for hit in hits:
            print('FAIL sensitive_strings', hit)
        return 1

    report = run_checks()
    checks = report['results']

    def result(name, passed, detail=''):
        checks.append({'check': name, 'passed': bool(passed), 'detail': detail})

    documents = {name: load(CONTRACTS / name) for name in SCHEMAS + APIS}
    offline_documents = {(CONTRACTS / name).as_uri(): doc for name, doc in documents.items()}
    offline_documents.update({doc['$id']: doc for doc in documents.values() if '$id' in doc})
    registry = Registry().with_resources(
        (uri, Resource.from_contents(doc)) for uri, doc in offline_documents.items() if '$schema' in doc
    )
    for name in SCHEMAS:
        try:
            Draft202012Validator.check_schema(documents[name])
            result(f'draft2020-12:{name}', True)
        except Exception as error:
            result(f'draft2020-12:{name}', False, str(error))

    for name in APIS:
        try:
            # Resolve against the local contract inventory, including reserved $ids.
            spec = SchemaPath.from_dict(
                documents[name], base_uri=(CONTRACTS / name).as_uri(),
                handlers={'file': offline_documents.__getitem__, 'https': offline_documents.__getitem__},
            )
            OpenAPIV31SpecValidator(spec).validate()
            result(f'openapi3.1:{name}', True)
        except Exception as error:
            result(f'openapi3.1:{name}', False, str(error))

    cases = load(FIXTURES / 'validation-cases.json')['cases']
    suffixes = {'.valid.json': (True, None), '.invalid.json': (False, None),
                '.domain-invalid.json': (True, False)}
    expected = {p.name for p in FIXTURES.glob('*.json') if p.name.endswith(tuple(suffixes))}
    listed = {case['file'] for case in cases}
    result('fixture_inventory', listed == expected and len(listed) == len(cases), f'{len(expected)} named fixtures')
    for case in cases:
        name = case['file']
        shape, domain = next(expected for suffix, expected in suffixes.items() if name.endswith(suffix))
        document = documents[case['schema']]
        fragment = case.get('schemaRef', '')
        subject = {'$ref': document['$id'] + fragment} if fragment else document
        validator = Draft202012Validator(subject, registry=registry, format_checker=FormatChecker())
        data = load(FIXTURES / name)
        result(f'fixture_draft2020-12:{name}', validator.is_valid(data) == shape == case['shapeValid'])
        if domain is False:
            result(f'fixture_domain_rejection:{name}', case['domainValid'] is False and bool(graph_domain(data)))

    with sqlite3.connect(':memory:') as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript((CONTRACTS / 'storage-v2.sql').read_text(encoding='utf-8'))
        for extension in load(CONTRACTS / 'schema-extensions.json'):
            db.execute(extension['sql'])
        db.executescript((CONTRACTS / 'semantic-storage.sql').read_text(encoding='utf-8'))
        result('sqlite_storage_v2_foreign_key_check', not db.execute('PRAGMA foreign_key_check').fetchall())
    for task in ('decisions', 'writing', 'trace'):
        Draft202012Validator.check_schema(load(CONTRACTS / f'semantic-{task}.schema.json'))

    catalog = load(CONTRACTS / 'requirements.json')
    requirements = catalog['requirements']
    for req in requirements:
        status = req['coverage']
        evidence = req.get('evidence', [])
        valid = status in ('implemented', 'partial', 'specified_not_implemented') and (
            status == 'specified_not_implemented' or bool(evidence)
        )
        for entry in evidence:
            target = (REPO / entry['path']).resolve()
            valid &= target.is_relative_to(REPO) and target.is_file() and bool(entry['scope'])
        result(f'coverage_evidence:{req["id"]}', valid)

    result('sensitive_strings', True)
    manifest = load(MANIFEST)
    files = inventory()
    if args.update_manifest and all(check['passed'] for check in checks):
        manifest['files'] = files
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                            encoding='utf-8', newline='\n')
    stored = manifest.get('files', [])
    stored_by_path = {entry['path']: entry for entry in stored}
    actual_by_path = {entry['path']: entry for entry in files}
    changed = sorted(name for name in stored_by_path.keys() | actual_by_path.keys()
                     if stored_by_path.get(name) != actual_by_path.get(name))
    generated = [name for name in actual_by_path
                 if {'graphify-out', '__pycache__'} & set(Path(name).parts)]
    result('manifest_inventory_sha256',
           not generated and not changed and len(stored_by_path) == len(stored),
           ', '.join(generated or changed) or f'{len(files)} files')

    failed = sum(not check['passed'] for check in checks)
    report['summary'].update(checks=len(checks), passed=len(checks) - failed, failed=failed)

    print(json.dumps(report['summary'], ensure_ascii=False))
    for check in checks:
        if not check['passed']:
            print('FAIL', check['check'], check['detail'])
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
