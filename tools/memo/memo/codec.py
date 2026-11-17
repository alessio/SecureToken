"""Strict JSON codec: a value is cacheable only if it round-trips to an equal value."""
import json


def encode(value) -> str:
    """Serialise ``value`` to canonical JSON text, or raise TypeError.

    Rejects anything JSON cannot represent faithfully: tuples, non-str dict keys
    (including colliding keys), NaN/Infinity, bytes, sets and arbitrary objects.
    """
    try:
        text = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise TypeError(f"memoized results must be plain JSON: {exc}") from exc
    if not _same(json.loads(text), value):
        raise TypeError("memoized results must be plain JSON (lists, str-keyed dicts, "
                        "str, int, float, bool, None); value does not round-trip")
    return text


def decode(text: str):
    """Parse standard JSON text, returning a fresh, independent value on every call.

    Raises ValueError on invalid JSON, and on NaN, Infinity and -Infinity, which
    ``json.loads`` would otherwise accept although they are not standard JSON.
    """
    return json.loads(text, parse_constant=_reject_constant)


def _reject_constant(name):
    raise ValueError(f"{name} is not standard JSON")


def _same(a, b) -> bool:
    """Equality that also requires identical container and scalar types."""
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return a == b
