"""The repository-wide check: every deployment record and every release."""
import json
import os

from deploytool.artefacts import ARTEFACT_FILES
from deploytool.networks import NETWORKS
from deploytool.record import record_problems
from deploytool.sums import sums_problems

NOTICE = "> **Research code, not audited, testnet only.** Do not hold real value with this contract."
NOTICE_LINES = 5


def _entries(directory):
    return sorted(os.listdir(directory)) if os.path.isdir(directory) else []


def _deployment_problems(repo_root):
    base = os.path.join(repo_root, "deployments")
    problems = []
    for entry in _entries(base):
        rel = f"deployments/{entry}"
        full = os.path.join(base, entry)
        if os.path.isfile(full):
            if entry != "README.md":
                problems.append(f"{rel}: only README.md may sit at the top of deployments/")
            continue
        if entry not in NETWORKS:
            problems.append(f"{rel}: not an allowed network folder (allowed: {', '.join(sorted(NETWORKS))})")
            continue
        for name in _entries(full):
            path = f"{rel}/{name}"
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
            problems += record_problems(record, path=path, repo_root=repo_root)
    return problems


def _release_problems(repo_root):
    base = os.path.join(repo_root, "releases")
    problems = []
    for entry in _entries(base):
        full = os.path.join(base, entry)
        if entry == "_template" or not os.path.isdir(full):
            continue
        rel = f"releases/{entry}"
        notes = os.path.join(full, "RELEASE.md")
        if not os.path.isfile(notes):
            problems.append(f"{rel}/RELEASE.md: missing")
        else:
            with open(notes, encoding="utf-8") as f:
                head = [next(f, "").rstrip("\n") for _ in range(NOTICE_LINES)]
            if NOTICE not in head:
                problems.append(f"{rel}/RELEASE.md: the first {NOTICE_LINES} lines must contain exactly: {NOTICE}")
        art = os.path.join(full, "artefacts")
        held = [n for n in _entries(art) if n != ".gitkeep"]
        if held:
            problems += [p.replace(art, f"{rel}/artefacts", 1) for p in sums_problems(art)]
            problems += [f"{rel}/artefacts/{n}: required file is missing" for n in ARTEFACT_FILES if n not in held]
    return problems


def repo_problems(repo_root: str) -> list:
    """Every problem in `deployments/` and `releases/` of the repository; [] when clean."""
    return _deployment_problems(repo_root) + _release_problems(repo_root)
