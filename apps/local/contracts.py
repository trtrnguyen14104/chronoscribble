import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "packages" / "contracts"
RENDERER = ROOT / "dist" / "renderer"
API_ID = "https://specs.example.invalid/ai-notebook/v2/openapi.json"


def read_contract(name):
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


DEFAULTS = read_contract("defaults.json")


class AppError(Exception):
    def __init__(self, status, code, message, revision=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.revision = revision


@dataclass
class Reply:
    body: object = None
    status: int = 200
    headers: dict = field(default_factory=dict)


def require(condition, status, code, message):
    if not condition:
        raise AppError(status, code, message)


def renderer_font(name):
    path = RENDERER / name
    require(path.is_file(), 503, "RENDERER_BUILD_REQUIRED", "Run npm run build to install the renderer fonts.")
    return path


def match_revision(value, revision):
    if not value:
        raise AppError(428, "PRECONDITION_REQUIRED", "Fetch the latest version before saving.")
    if value != f'"{revision}"':
        raise AppError(
            409, "STALE_VERSION",
            "This item changed in another tab. Your draft has been kept.", revision,
        )


def stamp(moment=None):
    return (moment or datetime.now(timezone.utc)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id():
    return str(uuid4())


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


formats = FormatChecker()


@formats.checks("date-time", raises=(ValueError, OverflowError))
def valid_datetime(value):
    if not isinstance(value, str):
        return True
    return bool(
        re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})", value)
        and datetime.fromisoformat(value.upper()).tzinfo
    )


@formats.checks("uri", raises=ValueError)
def valid_uri(value):
    return not isinstance(value, str) or bool(
        not re.search(r"[\x00-\x20\x7f]", value) and urlsplit(value).scheme
    )


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise RuntimeError(f"Duplicate runtime API key: {key}")
        result[key] = value
    return result


class Api:
    def __init__(self):
        spec = json.loads((CONTRACTS / "openapi.json").read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
        self.spec = spec
        self.routes = []
        signatures, ids = set(), set()
        for path, operations in spec["paths"].items():
            parts = re.split(r"\{(\w+)\}", path)
            pattern = re.escape("/api/v1") + re.escape(parts[0])
            for name, suffix in zip(parts[1::2], parts[2::2]):
                pattern += f"(?P<{name}>[^/]+)" + re.escape(suffix)
            for method, operation in operations.items():
                signature = (method, re.sub(r"\{\w+\}", "{}", path))
                identifier = operation["operationId"]
                if signature in signatures or identifier in ids:
                    raise RuntimeError(f"Duplicate runtime API operation: {method} {path} ({identifier})")
                signatures.add(signature)
                ids.add(identifier)
                self.routes.append((method.upper(), re.compile(pattern), operation))

        schemas = [read_contract(name) for name in (
            "domain.schema.json", "extraction.schema.json", "study.schema.json",
        )]
        schemas.append({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": API_ID,
            "components": spec["components"],
        })
        self.registry = Registry().with_resources(
            (schema["$id"], Resource.from_contents(schema)) for schema in schemas
        )
        self.validators = {}

    def route(self, method, path):
        for verb, pattern, operation in self.routes:
            match = pattern.fullmatch(path) if verb == method else None
            if match:
                return operation, match.groupdict()
        raise AppError(404, "NOT_FOUND", "Endpoint not found.")

    def validator(self, schema):
        key = compact(schema)
        validator = self.validators.get(key)
        if validator is None:
            validator = Draft202012Validator(
                {"$id": API_ID, "components": self.spec["components"], **schema},
                registry=self.registry, format_checker=formats,
            )
            self.validators[key] = validator
        return validator

    def validates(self, schema, instance):
        return self.validator(schema).is_valid(instance)
