"""Check a target tree (and optionally the archive it came from) against a manifest.

Every check returns a list of `Problem`s; an empty list means the check passed.
"""
import os
import stat
from dataclasses import dataclass

from importcheck.digest import sha256_file
from importcheck.junk import find_junk, is_junk


@dataclass(frozen=True)
class Problem:
    kind: str     # e.g. "missing", "mismatch", "junk", "source-mismatch", "unaccounted"
    path: str     # relative POSIX path the problem is about
    detail: str = ""

    def __str__(self):
        return f"{self.kind}: {self.path}" + (f" ({self.detail})" if self.detail else "")


def verify(manifest, root, source_root=None) -> list:
    """All checks: target hashes, no junk under `root`, and (if given) the source tree."""
    problems = verify_targets(manifest, root)
    problems += [Problem("junk", p, "operating-system junk must not be committed")
                 for p in find_junk(root)]
    if source_root is not None:
        problems += verify_sources(manifest, source_root)
    return problems


def verify_targets(manifest, root) -> list:
    """Each target must be a regular file, reached without symlinks, with the recorded SHA-256."""
    problems = []
    for e in manifest.entries:
        problem = _check_file(root, e.target, e.sha256)
        if problem:
            kind, detail = problem
            problems.append(Problem(kind, e.target, detail))
    return problems


def verify_sources(manifest, source_root) -> list:
    """Check the archive tree: every source hashes as recorded, every dropped file exists
    (and equals the kept copy when it is dropped as a duplicate), and nothing is unaccounted for."""
    problems = []
    for e in manifest.entries:
        problem = _check_file(source_root, e.source, e.source_sha256)
        if problem:
            kind, detail = problem
            problems.append(Problem("source-" + kind, e.source, detail))

    source_sha = {e.source: e.source_sha256 for e in manifest.entries}
    for d in manifest.dropped:
        path = _join(source_root, d.source)
        if not os.path.lexists(path):
            problems.append(Problem("dropped-missing", d.source, "listed as dropped, not in the source"))
        elif d.same_as is not None and not _same_file_hash(path, source_sha[d.same_as]):
            problems.append(Problem("not-a-duplicate", d.source, f"differs from {d.same_as}"))

    problems += [Problem("unaccounted", p, "neither imported nor dropped")
                 for p in find_unaccounted(manifest, source_root)]
    return problems


def find_unaccounted(manifest, source_root) -> list:
    """Sorted source files that are neither imported nor dropped. Junk is implicitly dropped."""
    accounted = {e.source for e in manifest.entries} | {d.source for d in manifest.dropped}
    found = []
    for dirpath, dirnames, filenames in os.walk(source_root, followlinks=False):
        dirnames[:] = [d for d in dirnames if not is_junk(d)]
        rel_dir = os.path.relpath(dirpath, source_root)
        prefix = "" if rel_dir == os.curdir else rel_dir.replace(os.sep, "/") + "/"
        found.extend(prefix + name for name in filenames
                     if not is_junk(name) and prefix + name not in accounted)
    return sorted(found)


def _join(root, rel):
    return os.path.join(root, *rel.split("/"))


def _check_file(root, rel, expected_sha):
    """Return None if `rel` under `root` is a plain file with `expected_sha`, else (kind, detail)."""
    path = _join(root, rel)
    if not os.path.lexists(path):
        return "missing", "file not found"
    if os.path.realpath(path) != _join(os.path.realpath(root), rel):
        return "not-a-file", "path is or goes through a symlink"
    if not stat.S_ISREG(os.lstat(path).st_mode):
        return "not-a-file", "not a regular file"
    actual = sha256_file(path)
    if actual != expected_sha:
        return "mismatch", f"sha256 {actual}, manifest has {expected_sha}"
    return None


def _same_file_hash(path, expected_sha):
    st = os.lstat(path)
    return stat.S_ISREG(st.st_mode) and sha256_file(path) == expected_sha
