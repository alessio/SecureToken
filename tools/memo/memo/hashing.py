"""Deterministic input hashing: identical inputs give identical keys in any process."""
import hashlib
import json


def _canon(value):
    """Convert a value to a type-tagged, JSON-serialisable canonical form.

    Exact types only: subclasses are rejected so that no two distinct inputs
    can share a tag (e.g. a str subclass named "bytes").
    """
    t = type(value)
    if value is None:
        return None
    if t is bool:
        return ["bool", value]
    if t is float:
        return ["float", repr(value)]  # repr keeps nan/inf/-0.0 distinct and JSON-safe
    if t in (int, str):
        return [t.__name__, value]
    if t is bytes:
        return ["bytes", value.hex()]
    if t in (list, tuple):
        return [t.__name__, [_canon(v) for v in value]]
    if t is dict:
        return ["dict", sorted((json.dumps(_canon(k)), _canon(v)) for k, v in value.items())]
    if t in (set, frozenset):
        return [t.__name__, sorted(json.dumps(_canon(v)) for v in value)]
    raise TypeError(f"cannot hash value of type {t.__name__} for memoization")


def stable_key(namespace: str, version: str, args: tuple, kwargs: dict) -> str:
    payload = json.dumps([namespace, version, _canon(tuple(args)), _canon(dict(kwargs))],
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()
