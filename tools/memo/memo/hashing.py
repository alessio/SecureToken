"""Deterministic input hashing: identical inputs give identical keys in any process."""
import hashlib
import json


def _canon(value):
    """Convert a value to a type-tagged, JSON-serialisable canonical form."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float, str)):
        return [type(value).__name__, value]
    if isinstance(value, bytes):
        return ["bytes", value.hex()]
    if isinstance(value, (list, tuple)):
        return [type(value).__name__, [_canon(v) for v in value]]
    if isinstance(value, dict):
        return ["dict", sorted((json.dumps(_canon(k)), _canon(v)) for k, v in value.items())]
    if isinstance(value, (set, frozenset)):
        return ["set", sorted(json.dumps(_canon(v)) for v in value)]
    raise TypeError(f"cannot hash value of type {type(value).__name__} for memoization")


def stable_key(namespace: str, version: str, args: tuple, kwargs: dict) -> str:
    payload = json.dumps([namespace, version, _canon(tuple(args)), _canon(dict(kwargs))],
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()
