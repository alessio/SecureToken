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


def file_problems(path: str, data: bytes) -> list:
    """Why `path` (with contents `data`) does not carry the project licence. Empty means fine."""
    if _is_exempt(path) or b"\0" in data:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return []
    problems = [f"{path}: {_SPDX[:-1]} is {i}, expected {PROJECT_LICENCE}"
                for i in spdx_ids(text) if i != PROJECT_LICENCE]
    base = posixpath.basename(path)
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
