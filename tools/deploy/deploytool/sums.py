"""SHA256SUMS: the format `sha256sum --check --strict` reads."""
import hashlib
import os
import re

from deploytool.links import is_link

SUMS_NAME = "SHA256SUMS"
SKIPPED = (SUMS_NAME, ".gitkeep")
_LINE = re.compile(r"([0-9a-f]{64})  ([^/\n]+)")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _listing(directory: str):
    """(regular file names, other entry names), both sorted, without SHA256SUMS and .gitkeep."""
    files, others = [], []
    for name in sorted(os.listdir(directory)):
        if name in SKIPPED:
            continue
        path = os.path.join(directory, name)
        if os.path.isfile(path) and not os.path.islink(path):
            files.append(name)
        else:
            others.append(name)
    return files, others


def _expected(directory: str, files) -> str:
    return "".join(f"{sha256_file(os.path.join(directory, n))}  {n}\n" for n in files)


def write_sums(directory: str) -> str:
    """Write SHA256SUMS over the regular files of `directory` and return its text.

    ValueError for a subdirectory or any other entry that is not a regular file.
    """
    if is_link(directory):
        raise ValueError(f"{directory} is a symlink")
    files, others = _listing(directory)
    if others:
        raise ValueError(f"{directory}: not a regular file: {', '.join(others)}")
    if not files:
        raise ValueError(f"{directory}: no files to list")
    if os.path.islink(os.path.join(directory, SUMS_NAME)):
        raise ValueError(f"{directory}/{SUMS_NAME} is a symlink")
    text = _expected(directory, files)
    with open(os.path.join(directory, SUMS_NAME), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return text


def sums_problems(directory: str) -> list:
    """Problems of `directory`'s SHA256SUMS; [] when it matches the folder exactly."""
    if is_link(directory):
        return [f"{directory}: is a symlink, not read"]
    if not os.path.isdir(directory):
        return [f"{directory}: not a directory"]
    files, others = _listing(directory)
    problems = [f"{directory}/{n}: not a regular file (SHA256SUMS covers regular files only)" for n in others]
    sums_path = os.path.join(directory, SUMS_NAME)
    if os.path.islink(sums_path):
        return problems + [f"{directory}/{SUMS_NAME}: is a symlink, not read"]
    if not os.path.isfile(sums_path):
        return problems + [f"{directory}/{SUMS_NAME}: missing"]
    with open(sums_path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return problems + [f"{directory}/{SUMS_NAME}: not UTF-8"]
    if text and not text.endswith("\n"):
        problems.append(f"{directory}/{SUMS_NAME}: no newline at the end")
    listed, malformed = [], False
    # Split on "\n" only: sha256sum --check --strict does, so \r, \x0b, \x1c, \x85 and \u2028 must fail.
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    for number, line in enumerate(lines, 1):
        m = _LINE.fullmatch(line)
        if not m:
            problems.append(f"{directory}/{SUMS_NAME}: line {number} is malformed "
                            "(want 64 lower-case hex digits, two spaces, a file name)")
            malformed = True
            continue
        listed.append((m.group(2), m.group(1)))
    if malformed:
        return problems
    names = [n for n, _ in listed]
    for name in sorted({n for n in names if names.count(n) > 1}):
        problems.append(f"{directory}/{SUMS_NAME}: {name} is listed more than once")
    for name, digest in listed:
        if name in SKIPPED:
            problems.append(f"{directory}/{SUMS_NAME}: {name} must not be listed")
        elif name in files:
            if sha256_file(os.path.join(directory, name)) != digest:
                problems.append(f"{directory}/{name}: SHA-256 does not match {SUMS_NAME}")
        elif name not in others:
            problems.append(f"{directory}/{name}: listed in {SUMS_NAME} but missing")
    for name in files:
        if name not in names:
            problems.append(f"{directory}/{name}: not listed in {SUMS_NAME}")
    if not problems and names != sorted(names):
        problems.append(f"{directory}/{SUMS_NAME}: lines are not sorted by name")
    return problems
