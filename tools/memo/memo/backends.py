"""Storage backends: an in-process LRU and a shared on-disk LRU. Both store JSON text."""
import os
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

from . import codec

MISSING = object()


def default_cache_dir() -> Path:
    """Shared cache dir; outside the repo unless MEMO_CACHE_DIR says otherwise."""
    env = os.environ.get("MEMO_CACHE_DIR")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "securetoken" / "memo"


class MemoryLRU:
    """Thread-safe in-process LRU."""

    def __init__(self, maxsize: int):
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        self.maxsize = maxsize
        self._data = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self):
        with self._lock:
            return len(self._data)

    def get(self, key):
        with self._lock:
            if key not in self._data:
                return MISSING
            self._data.move_to_end(key)
            return self._data[key]

    def set(self, key, value):
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)


def _stat(path: Path):
    """stat() that tolerates entries removed concurrently by another thread or process."""
    try:
        return path.stat()
    except FileNotFoundError:
        return None


class DiskBackend:
    """File-per-entry store of JSON text, shared by every thread on the machine/mount.

    Recency is tracked by mtime. Deliberately has no ``clear``: see ``memo.admin``.
    """

    def __init__(self, root=None, max_entries: int = 10_000):
        self.root = Path(root) if root else default_cache_dir()
        self.max_entries = max_entries

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def _entries(self):
        return list(self.root.glob("*/*.json")) if self.root.exists() else []

    def get_text(self, key):
        path = self._path(key)
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            return MISSING  # missing, unreadable or not UTF-8: treat as a miss
        try:
            codec.decode(text)
        except ValueError:
            return MISSING  # corrupt, non-standard such as NaN, or 1e999: treat as a miss
        try:
            os.utime(path)
        except OSError:
            pass
        return text

    def set_text(self, key, text: str):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, path)  # atomic: readers never see partial writes
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise
        self._evict()

    def _evict(self):
        stats = [(p, s) for p in self._entries() if (s := _stat(p)) is not None]
        overflow = len(stats) - self.max_entries
        if overflow <= 0:
            return
        stats.sort(key=lambda ps: ps[1].st_mtime)
        for p, _ in stats[:overflow]:
            p.unlink(missing_ok=True)

    def stats(self) -> dict:
        sizes = [s.st_size for p in self._entries() if (s := _stat(p)) is not None]
        return {"dir": str(self.root), "entries": len(sizes), "bytes": sum(sizes)}
