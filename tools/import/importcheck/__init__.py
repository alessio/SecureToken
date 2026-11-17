"""Verify that an imported tree matches its import manifest.

Public interface:
- `parse_manifest(text)` / `load_manifest(path)` -> `Manifest`, raising `ManifestError`
- `verify(manifest, root, source_root=None)` -> list of `Problem` (empty means verified)
- `verify_targets`, `verify_sources`, `find_unaccounted`, `find_junk`, `sha256_file`
- `change_reason_problems(target, change)` -> list of str (empty means the reason follows the rule)
- `resolve_reference(root, base, components, targets)` -> repository path, raising `UnresolvedReference`
"""
from importcheck.digest import sha256_file
from importcheck.junk import find_junk, is_junk
from importcheck.manifest import Dropped, Entry, Manifest, ManifestError, load_manifest, parse_manifest
from importcheck.reasons import change_reason_problems, split_reasons
from importcheck.refs import UnresolvedReference, join_reference, resolve_reference
from importcheck.verify import Problem, find_unaccounted, verify, verify_sources, verify_targets

__all__ = [
    "Dropped", "Entry", "Manifest", "ManifestError", "Problem", "UnresolvedReference",
    "change_reason_problems", "find_junk", "find_unaccounted", "is_junk", "join_reference",
    "load_manifest", "parse_manifest", "resolve_reference", "sha256_file", "split_reasons",
    "verify", "verify_sources", "verify_targets",
]
