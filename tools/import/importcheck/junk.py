"""Detect operating-system junk left behind by archiving tools (macOS Finder in particular)."""
import os

JUNK_NAMES = frozenset({".DS_Store", "__MACOSX"})
APPLEDOUBLE_PREFIX = "._"
DEFAULT_SKIP_DIRS = (".git",)


def is_junk(name: str) -> bool:
    """True for `.DS_Store`, `__MACOSX` and AppleDouble (`._*`) names."""
    return name in JUNK_NAMES or name.startswith(APPLEDOUBLE_PREFIX)


def find_junk(root, skip_dirs=DEFAULT_SKIP_DIRS) -> list:
    """Return the sorted relative POSIX paths of junk files and directories under `root`.

    A junk directory is reported once, without its contents. Directories named in
    `skip_dirs` are not searched, and symlinked directories are not followed.
    """
    skip = frozenset(skip_dirs)
    found = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(dirpath, root)
        prefix = "" if rel_dir == os.curdir else rel_dir.replace(os.sep, "/") + "/"
        keep = []
        for name in dirnames:
            if is_junk(name):
                found.append(prefix + name)
            elif name not in skip:
                keep.append(name)
        dirnames[:] = keep
        found.extend(prefix + name for name in filenames if is_junk(name))
    return sorted(found)
