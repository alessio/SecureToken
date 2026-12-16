"""Symlink checks that a trailing slash cannot get past."""
import os


def is_link(path: str) -> bool:
    """True if `path` is a symlink. `link/` counts: os.path.islink resolves a path that ends in a separator."""
    return os.path.islink(path.rstrip(os.sep) or os.sep)
