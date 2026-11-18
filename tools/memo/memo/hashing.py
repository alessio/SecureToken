"""Deterministic input hashing: identical inputs give identical keys in any process.

``FORMAT`` versions the key derivation and the entry format. Bump it whenever either one
changes. Every key then changes, so entries written under the old format become
unreachable instead of being misread, and the disk LRU evicts them first, as the oldest.
"""
import hashlib
import json

FORMAT = "2"


def _dumps(value) -> str:
    """Compact JSON, with the separators of ``JSON.stringify``.

    Unlike ``JSON.stringify``, DEL (0x7F) and every non-ASCII character are escaped as
    lower-case \\uXXXX (``ensure_ascii``), with characters above U+FFFF as surrogate pairs.
    """
    return json.dumps(value, separators=(",", ":"))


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
        return ["dict", sorted((_dumps(_canon(k)), _canon(v)) for k, v in value.items())]
    if t in (set, frozenset):
        return [t.__name__, sorted(_dumps(_canon(v)) for v in value)]
    raise TypeError(f"cannot hash value of type {t.__name__} for memoization")


def stable_key(namespace: str, version: str, args: tuple, kwargs: dict) -> str:
    """SHA-256 hex digest of ``[FORMAT, namespace, version, args, kwargs]`` in canonical form."""
    payload = _dumps([FORMAT, namespace, version, _canon(tuple(args)), _canon(dict(kwargs))])
    return hashlib.sha256(payload.encode()).hexdigest()
