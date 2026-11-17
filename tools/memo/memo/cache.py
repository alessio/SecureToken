"""The ``memoize`` decorator: in-process LRU in front of the shared disk LRU.

Both tiers hold the same canonical JSON text, and every call returns a freshly
decoded value, so the result is identical whichever tier served it, and callers
cannot mutate cached state.
"""
import functools
import threading
import warnings

from . import codec
from .backends import MISSING, DiskBackend, MemoryLRU
from .hashing import stable_key

_DEFAULT = object()


def memoize(*, namespace: str, version: str, maxsize: int = 1024, disk=_DEFAULT):
    """Memoize a pure, deterministic function whose inputs and outputs contain NO secrets.

    namespace: stable, unique name (e.g. "vectors.enroll_digest"); never reuse.
    version:   bump whenever the function's semantics change.
    disk:      DiskBackend to share results across threads; None = memory only.

    Results must be plain JSON (see ``memo.codec``), or TypeError is raised on every call.
    Deliberately exposes no ``cache_clear``: clearing is manual or daily CI only.
    """
    backend = DiskBackend() if disk is _DEFAULT else disk

    def decorator(fn):
        lru = MemoryLRU(maxsize)
        info = {"hits": 0, "misses": 0}
        info_lock = threading.Lock()

        def count(field):
            with info_lock:
                info[field] += 1

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = stable_key(namespace, version, args, kwargs)
            text = lru.get(key)
            if text is MISSING and backend is not None:
                text = backend.get_text(key)
                if text is not MISSING:
                    lru.set(key, text)
            if text is not MISSING:
                count("hits")
                return codec.decode(text)
            count("misses")
            text = codec.encode(fn(*args, **kwargs))  # validate before touching any tier
            lru.set(key, text)
            if backend is not None:
                try:
                    backend.set_text(key, text)
                except OSError as exc:
                    warnings.warn(f"memo: result not written to shared cache: {exc}",
                                  RuntimeWarning, stacklevel=2)
            return codec.decode(text)

        def cache_info():
            with info_lock:
                return {**info, "size": len(lru), "maxsize": maxsize}

        wrapper.cache_info = cache_info
        return wrapper

    return decorator
