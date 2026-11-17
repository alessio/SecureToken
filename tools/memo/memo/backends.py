"""Storage backends: an in-process LRU and a shared on-disk LRU."""
import json
import os
import tempfile
from collections import OrderedDict
from pathlib import Path

MISSING = object()


def default_cache_dir() -> Path:
    """Shared cache dir; outside the repo unless MEMO_CACHE_DIR says otherwise."""
    env = os.environ.get("MEMO_CACHE_DIR")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "securetoken" / "memo"


class MemoryLRU:
    def __init__(self, maxsize: int):
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        self.maxsize = maxsize
        self._data = OrderedDict()

    def __len__(self):
        return len(self._data)

    def get(self, key):
        if key not in self._data:
            return MISSING
        self._data.move_to_end(key)
        return self._data[key]

    def set(self, key, value):
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)


class DiskBackend:
    """JSON-only (no pickle) file-per-entry store; recency tracked by mtime."""

    def __init__(self, root=None, max_entries: int = 10_000):
        self.root = Path(root) if root else default_cache_dir()
        self.max_entries = max_entries

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def _entries(self):
        return list(self.root.glob("*/*.json")) if self.root.exists() else []

    def get(self, key):
        path = self._path(key)
        try:
            with open(path, encoding="utf-8") as fh:
                value = json.load(fh)["v"]
        except (OSError, ValueError, KeyError, TypeError):
            return MISSING
        try:
            os.utime(path)
        except OSError:
            pass
        return value

    def set(self, key, value):
        try:
            data = json.dumps({"v": value})
        except (TypeError, ValueError) as exc:
            raise TypeError(f"memoized results must be JSON-serialisable: {exc}") from exc
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.replace(tmp, path)  # atomic: concurrent readers never see partial writes
        self._evict()

    def _evict(self):
        entries = self._entries()
        overflow = len(entries) - self.max_entries
        if overflow <= 0:
            return
        entries.sort(key=lambda p: p.stat().st_mtime)
        for p in entries[:overflow]:
            p.unlink(missing_ok=True)

    def clear(self) -> int:
        entries = self._entries()
        for p in entries:
            p.unlink(missing_ok=True)
        return len(entries)

    def stats(self) -> dict:
        entries = self._entries()
        return {"dir": str(self.root), "entries": len(entries),
                "bytes": sum(p.stat().st_size for p in entries)}
