"""The ``memoize`` decorator: in-process LRU in front of the shared disk LRU."""
import functools

from .backends import MISSING, DiskBackend, MemoryLRU
from .hashing import stable_key

_DEFAULT = object()


def memoize(*, namespace: str, version: str, maxsize: int = 1024, disk=_DEFAULT):
    """Memoize a pure function.

    namespace: stable, unique name (e.g. "token.validate"); never reuse.
    version:   bump whenever the function's semantics change.
    disk:      DiskBackend to share results across threads; None = memory only.

    Deliberately exposes no ``cache_clear``: clearing is manual or daily CI only.
    """
    backend = DiskBackend() if disk is _DEFAULT else disk

    def decorator(fn):
        lru = MemoryLRU(maxsize)
        info = {"hits": 0, "misses": 0}

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = stable_key(namespace, version, args, kwargs)
            value = lru.get(key)
            if value is MISSING and backend is not None:
                value = backend.get(key)
                if value is not MISSING:
                    lru.set(key, value)
            if value is not MISSING:
                info["hits"] += 1
                return value
            info["misses"] += 1
            value = fn(*args, **kwargs)
            lru.set(key, value)
            if backend is not None:
                backend.set(key, value)
            return value

        wrapper.cache_info = lambda: {**info, "size": len(lru), "maxsize": maxsize}
        return wrapper

    return decorator
