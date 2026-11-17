"""Parse and validate an import manifest.

On-disk format (JSON):

    {
      "version": 1,
      "description": "optional free text",
      "files": {
        "<target path>": {"source": "<path in the archive>", "sha256": "<hex>"},
        "<target path>": {"source": "...", "sha256": "<target hex>",
                          "source_sha256": "<source hex>", "change": "<why they differ>"}
      },
      "dropped": [
        {"reason": "<why>", "files": {"<path in the archive>": "<imported source it duplicates>" | null}}
      ]
    }

An entry without `change` is a byte-for-byte copy, so its source must hash to `sha256` too.
An entry with `change` records both hashes and the reason. All paths are relative POSIX paths.
"""
import json
import re
from dataclasses import dataclass
from typing import Optional

FORMAT_VERSION = 1
_TOP_KEYS = frozenset({"version", "description", "files", "dropped"})
_ENTRY_KEYS = frozenset({"source", "sha256", "source_sha256", "change"})
_DROPPED_KEYS = frozenset({"reason", "files"})
_SHA256 = re.compile(r"[0-9a-f]{64}")


class ManifestError(ValueError):
    """The manifest is malformed or inconsistent."""


@dataclass(frozen=True)
class Entry:
    target: str
    source: str
    sha256: str
    source_sha256: str
    change: Optional[str] = None


@dataclass(frozen=True)
class Dropped:
    source: str
    reason: str
    same_as: Optional[str] = None


@dataclass(frozen=True)
class Manifest:
    entries: tuple
    dropped: tuple = ()


def load_manifest(path) -> Manifest:
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        raise ManifestError(f"cannot read manifest {path}: {exc.strerror}") from None
    except UnicodeDecodeError as exc:
        raise ManifestError(f"cannot read manifest {path}: not UTF-8 "
                            f"({exc.reason} at byte {exc.start})") from None
    return parse_manifest(text)


def parse_manifest(text: str) -> Manifest:
    try:
        doc = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except ValueError as exc:  # json.JSONDecodeError and our duplicate-key error
        raise ManifestError(f"invalid manifest JSON: {exc}") from None
    if not isinstance(doc, dict):
        raise ManifestError("manifest must be a JSON object")
    _only_keys(doc, _TOP_KEYS, "manifest")
    version = doc.get("version")
    if type(version) is not int or version != FORMAT_VERSION:
        raise ManifestError(f"manifest version must be {FORMAT_VERSION}")
    if "description" in doc and not isinstance(doc["description"], str):
        raise ManifestError("description must be a string")
    files = doc.get("files")
    if not isinstance(files, dict):
        raise ManifestError("manifest must have a 'files' object")

    entries = tuple(_parse_entry(t, files[t]) for t in sorted(files))
    sources = {}
    for e in entries:
        if e.source in sources:
            raise ManifestError(f"source {e.source!r} is imported twice "
                                f"({sources[e.source]!r} and {e.target!r})")
        sources[e.source] = e.target

    dropped = _parse_dropped(doc.get("dropped", []), sources)
    return Manifest(entries=entries, dropped=dropped)


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key!r}")
        obj[key] = value
    return obj


def _only_keys(obj, allowed, where):
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise ManifestError(f"{where}: unknown key(s) {', '.join(map(repr, unknown))}")


def _check_path(path, what="path") -> str:
    """Return `path` if it is a safe, normalised, relative POSIX path; raise otherwise."""
    if not isinstance(path, str) or not path:
        raise ManifestError(f"{what} must be a non-empty string")
    if "\\" in path or "\x00" in path or ":" in path:
        raise ManifestError(f"{what} {path!r} contains a forbidden character")
    if path.startswith("/"):
        raise ManifestError(f"{what} {path!r} must be relative")
    if any(part in ("", ".", "..") for part in path.split("/")):
        raise ManifestError(f"{what} {path!r} is not a normalised relative path")
    return path


def _check_sha(value, what):
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ManifestError(f"{what} must be 64 lowercase hex characters")
    return value


def _parse_entry(target, raw) -> Entry:
    _check_path(target, "target")
    where = f"files[{target!r}]"
    if not isinstance(raw, dict):
        raise ManifestError(f"{where} must be an object")
    _only_keys(raw, _ENTRY_KEYS, where)
    source = _check_path(raw.get("source"), f"{where}.source")
    sha256 = _check_sha(raw.get("sha256"), f"{where}.sha256")
    has_change, has_source_sha = "change" in raw, "source_sha256" in raw
    if has_change != has_source_sha:
        raise ManifestError(f"{where}: 'change' and 'source_sha256' must be given together")
    if not has_change:
        return Entry(target, source, sha256, sha256)
    change = raw["change"]
    if not isinstance(change, str) or not change.strip():
        raise ManifestError(f"{where}.change must be a non-empty reason")
    source_sha256 = _check_sha(raw["source_sha256"], f"{where}.source_sha256")
    if source_sha256 == sha256:
        raise ManifestError(f"{where}: has a 'change' but the target equals its source")
    return Entry(target, source, sha256, source_sha256, change)


def _parse_dropped(raw, imported_sources) -> tuple:
    if not isinstance(raw, list):
        raise ManifestError("'dropped' must be a list")
    dropped, seen = [], set()
    for i, group in enumerate(raw):
        where = f"dropped[{i}]"
        if not isinstance(group, dict):
            raise ManifestError(f"{where} must be an object")
        _only_keys(group, _DROPPED_KEYS, where)
        reason = group.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ManifestError(f"{where}.reason must be a non-empty string")
        files = group.get("files")
        if not isinstance(files, dict):
            raise ManifestError(f"{where}.files must be an object")
        for source in sorted(files):
            _check_path(source, f"{where} source")
            if source in imported_sources:
                raise ManifestError(f"{source!r} is both imported and dropped")
            if source in seen:
                raise ManifestError(f"{source!r} is dropped twice")
            seen.add(source)
            same_as = files[source]
            if same_as is not None:
                _check_path(same_as, f"{where}[{source!r}]")
                if same_as not in imported_sources:
                    raise ManifestError(
                        f"{source!r} is dropped as a duplicate of {same_as!r}, which is not imported")
            dropped.append(Dropped(source, reason, same_as))
    return tuple(dropped)
