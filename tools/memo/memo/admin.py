"""Administrative operations. Not imported by library code: clearing is manual or daily CI only."""
from pathlib import Path

from .backends import default_cache_dir


def clear_cache(root=None) -> int:
    """Delete every cache entry and orphaned temp file under ``root``. Returns the count."""
    root = Path(root) if root else default_cache_dir()
    if not root.exists():
        return 0
    removed = 0
    for pattern in ("*/*.json", "*/*.tmp"):
        for p in root.glob(pattern):
            try:
                p.unlink()
                removed += 1
            except FileNotFoundError:
                pass
    return removed
