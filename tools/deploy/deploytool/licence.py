"""The project licence rules (D1.4b, #87). Pure functions with no I/O: the caller passes the contents."""
import hashlib
import json
import posixpath
import re

PROJECT_LICENCE = "CC0-1.0"
# Copied from the real output of `sha256sum` on the CC0 1.0 legal code (the owner confirmed it on #87).
LICENCE_SHA256 = "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499"
LICENCE_SIZE = 7048
# Third-party copies and the frozen build snapshot keep their own headers.
EXEMPT = ("tools/deploy/tests/fixtures/sources/",)
# A source with this path segment in a standard-JSON input is third-party code (OpenZeppelin) and keeps its licence.
THIRD_PARTY_SEGMENT = "node_modules"
STANDARD_INPUT_SUFFIX = ".standard-input.json"

# Built in pieces, so that this file holds no SPDX line of its own (test_repo_licence scans it).
_SPDX = "SPDX-License-" + "Identifier:"
_CARGO_LICENCE = re.compile(r'^\s*license\s*=\s*"([^"]*)"', re.M)


def spdx_ids(text: str) -> list:
    """The identifier on each line that holds the SPDX tag, in order."""
    ids = []
    for line in text.split("\n"):
        if _SPDX in line:
            rest = line.split(_SPDX, 1)[1].strip()
            for closer in ("*/", "-->"):
                if rest.endswith(closer):
                    rest = rest[:-len(closer)].strip()
            ids.append(rest)
    return ids


def _is_exempt(path: str) -> bool:
    return any(path.startswith(prefix if prefix.endswith("/") else prefix + "/") for prefix in EXEMPT)


def is_third_party(name: str) -> bool:
    """True when `name`, a source name in a standard-JSON input, has a `node_modules` path segment."""
    return THIRD_PARTY_SEGMENT in name.split("/")


def standard_input_problems(path: str, text: str) -> list:
    """Why the standard-JSON input `text` embeds a project source that is not CC0-1.0 (#68).

    Each embedded source is one JSON string on one line, so the line scan cannot see its header.
    Third-party sources are skipped; a source with no `content` is a problem, as is any
    input that is not an object with a `sources` object.
    """
    try:
        doc = json.loads(text)
    except ValueError as exc:
        return [f"{path}: not valid JSON ({exc})"]
    sources = doc.get("sources") if isinstance(doc, dict) else None
    if not isinstance(sources, dict):
        return [f"{path}: no sources object"]
    problems = []
    for name in sorted(sources):
        entry = sources[name]
        content = entry.get("content") if isinstance(entry, dict) else None
        if not isinstance(content, str):
            problems.append(f"{path}: source {name} has no content")
        elif not is_third_party(name):
            problems += [f"{path}: source {name}: {_SPDX[:-1]} is {i}, expected {PROJECT_LICENCE}"
                         for i in spdx_ids(content) if i != PROJECT_LICENCE]
    return problems


def file_problems(path: str, data: bytes) -> list:
    """Why `path` (with contents `data`) does not carry the project licence. Empty means fine."""
    if _is_exempt(path) or b"\0" in data:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return []
    base = posixpath.basename(path)
    if base.endswith(STANDARD_INPUT_SUFFIX):
        return standard_input_problems(path, text)
    problems = [f"{path}: {_SPDX[:-1]} is {i}, expected {PROJECT_LICENCE}"
                for i in spdx_ids(text) if i != PROJECT_LICENCE]
    if base == "Cargo.toml":
        problems += [f"{path}: license is {m}, expected {PROJECT_LICENCE}"
                     for m in _CARGO_LICENCE.findall(text) if m != PROJECT_LICENCE]
    elif base == "package.json":
        try:
            doc = json.loads(text)
        except ValueError as exc:
            problems.append(f"{path}: not valid JSON ({exc})")
        else:
            if isinstance(doc, dict) and "license" in doc and doc["license"] != PROJECT_LICENCE:
                problems.append(f"{path}: license is {doc['license']!r}, expected {PROJECT_LICENCE}")
    return problems


def licence_file_problems(data: bytes) -> list:
    """Why `data` is not the pinned CC0 1.0 legal code. Empty means it is."""
    digest = hashlib.sha256(data).hexdigest()
    if len(data) == LICENCE_SIZE and digest == LICENCE_SHA256:
        return []
    return [f"LICENSE: expected {LICENCE_SIZE} bytes with SHA-256 {LICENCE_SHA256}, "
            f"got {len(data)} bytes with SHA-256 {digest}"]
