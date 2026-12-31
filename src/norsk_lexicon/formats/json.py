import hashlib
import json
from functools import cache

from jsonschema import Draft202012Validator


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def hash_text(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def check_schema(value, schema):
    _build_validator(canonical(schema)).validate(value)


@cache
def _build_validator(schema_json):
    return Draft202012Validator(json.loads(schema_json))
