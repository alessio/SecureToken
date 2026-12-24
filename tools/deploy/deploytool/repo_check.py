"""The repository-wide check: the root README.md, no README in .github/, every deployment record and every release.

Nothing is read through a symlink: a link anywhere in the walk is reported as a problem.
"""
import json
import os

from deploytool.artefacts import ARTEFACT_FILES
from deploytool.links import is_link
from deploytool.networks import NETWORKS
from deploytool.record import is_version_tag, record_problems
from deploytool.sums import sums_problems

NOTICE = "> **Research code, not audited, testnet only.** Do not hold real value with this contract."
NOTICE_LINES = 5


def _entries(directory):
    return sorted(os.listdir(directory)) if os.path.isdir(directory) else []


def _link(path, rel):
    """A problem line if `path` is a symlink, else None."""
    if is_link(path):
        return f"{rel}: is a symlink; symlinks are not followed"
    return None


def _deployment_problems(repo_root, networks=NETWORKS):
    base = os.path.join(repo_root, "deployments")
    link = _link(base, "deployments")
    if link:
        return [link]
    problems = []
    for entry in _entries(base):
        rel = f"deployments/{entry}"
        full = os.path.join(base, entry)
        link = _link(full, rel)
        if link:
            problems.append(link)
            continue
        if os.path.isfile(full):
            if entry != "README.md":
                problems.append(f"{rel}: only README.md may sit at the top of deployments/")
            continue
        if entry not in networks:
            problems.append(f"{rel}: not an allowed network folder (allowed: {', '.join(sorted(networks))})")
            continue
        for name in _entries(full):
            path = f"{rel}/{name}"
            link = _link(os.path.join(full, name), path)
            if link:
                problems.append(link)
                continue
            if name == ".gitkeep":
                continue
            if not name.endswith(".json") or not os.path.isfile(os.path.join(full, name)):
                problems.append(f"{path}: not a deployment record (only <contract>.json and .gitkeep are allowed)")
                continue
            try:
                with open(os.path.join(full, name), encoding="utf-8") as f:
                    record = json.load(f)
            except (OSError, ValueError) as exc:
                problems.append(f"{path}: cannot be read as JSON ({exc.__class__.__name__})")
                continue
            problems += record_problems(record, path=path, repo_root=repo_root, networks=networks)
    return problems


def _notice_problems(path, label):
    """Problems if `path` does not hold NOTICE exactly in its first NOTICE_LINES lines."""
    try:
        with open(path, encoding="utf-8") as f:
            head = [next(f, "").rstrip("\n") for _ in range(NOTICE_LINES)]
    except (OSError, ValueError) as exc:
        return [f"{label}: cannot be read as UTF-8 text ({exc.__class__.__name__})"]
    if NOTICE not in head:
        return [f"{label}: the first {NOTICE_LINES} lines must contain exactly: {NOTICE}"]
    return []


def _notes_problems(notes, rel):
    return _notice_problems(notes, f"{rel}/RELEASE.md")


def _readme_problems(repo_root):
    """The root README.md must be a regular file, not a link, and carry the research-only notice."""
    path = os.path.join(repo_root, "README.md")
    link = _link(path, "README.md")
    if link:
        return [link]
    if os.path.lexists(path) and not os.path.isfile(path):
        return ["README.md: not a regular file"]
    if not os.path.exists(path):
        return ["README.md: missing"]
    return _notice_problems(path, "README.md")


def _github_readme_problems(repo_root):
    """A README directly in .github/ is shown by GitHub in place of the root README.md."""
    base = os.path.join(repo_root, ".github")
    if is_link(base) or not os.path.isdir(base):
        return [link] if (link := _link(base, ".github")) else []
    problems = []
    for name in _entries(base):
        lower = name.lower()
        if lower != "readme" and not lower.startswith("readme."):
            continue
        link = _link(os.path.join(base, name), f".github/{name}")
        problems.append(link or f".github/{name}: GitHub shows it in place of the root README.md")
    return problems


def _release_problems(repo_root):
    base = os.path.join(repo_root, "releases")
    link = _link(base, "releases")
    if link:
        return [link]
    problems = []
    for entry in _entries(base):
        full = os.path.join(base, entry)
        rel = f"releases/{entry}"
        link = _link(full, rel)
        if entry == "_template" or (not link and not os.path.isdir(full)):
            continue
        if link:
            problems.append(link)
            continue
        if not is_version_tag(entry):
            problems.append(f"{rel}: a release folder is named by its version tag, for example v0.1.0-testnet "
                            "(releases/README.md)")
        notes = os.path.join(full, "RELEASE.md")
        link = _link(notes, f"{rel}/RELEASE.md")
        if link:
            problems.append(link)
        elif not os.path.isfile(notes):
            problems.append(f"{rel}/RELEASE.md: missing")
        else:
            problems += _notes_problems(notes, rel)
        art = os.path.join(full, "artefacts")
        link = _link(art, f"{rel}/artefacts")
        if link:
            problems.append(link)
            continue
        held = [n for n in _entries(art) if n != ".gitkeep"]
        if held:
            problems += [p.replace(art, f"{rel}/artefacts", 1) for p in sums_problems(art)]
            problems += [f"{rel}/artefacts/{n}: required file is missing" for n in ARTEFACT_FILES if n not in held]
    return problems


def repo_problems(repo_root: str, networks: dict = NETWORKS) -> list:
    """Every problem in the root `README.md`, `deployments/` and `releases/` of the repository; [] when clean.

    `networks` is for tests only (a test network for chain 31337); the CLI never changes it.
    """
    problems = []
    for check in (_readme_problems, _github_readme_problems, lambda root: _deployment_problems(root, networks), _release_problems):
        try:
            problems += check(repo_root)
        except OSError as exc:
            problems.append(f"{exc.filename or repo_root}: cannot be read ({exc.strerror})")
    return problems
