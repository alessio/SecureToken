"""Check the committed tree: every tracked package.json and the root's overrides, the root lockfile,
every foundry.toml, and the port pin files (ports/kotlin/apt-packages.txt and maven-jars.txt,
ports/swift/Package.swift and Package.resolved).

Only files that git tracks count, so a local node_modules or an uncommitted lockfile is ignored.
"""
import json
import os
import posixpath
import subprocess
import tomllib
from dataclasses import dataclass

from depcheck.errors import InputError
from depcheck.foundry import config_problems
from depcheck.npm import (
    declarations, dependency_specs, is_exact_version, lockfile_problems, override_problems, version_conflicts,
)
from depcheck.ports import (
    KOTLIN_APT_PACKAGES, KOTLIN_MAVEN_JARS, apt_names, apt_pin_problems, maven_paths, maven_pin_problems,
    swift_pin_problems, swift_requirement_problems,
)

PACKAGE_JSON = "package.json"
LOCKFILE = "package-lock.json"
LOCKFILE_NAMES = frozenset({LOCKFILE, "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml"})
FOUNDRY_CONFIG = "foundry.toml"
KOTLIN_APT = "ports/kotlin/apt-packages.txt"
KOTLIN_MAVEN = "ports/kotlin/maven-jars.txt"
SWIFT_MANIFEST = "ports/swift/Package.swift"
SWIFT_RESOLVED = "ports/swift/Package.resolved"


@dataclass(frozen=True)
class TreeReport:
    problems: list       # one line each; an empty list means the tree is pinned
    package_files: list  # the tracked package.json files checked
    lockfile: str        # the lockfile checked: LOCKFILE, or the path given instead
    foundry_files: list  # the tracked foundry.toml files checked
    swift_resolved: str  # the Package.resolved checked: SWIFT_RESOLVED, or the path given instead


def tracked_files(root) -> list:
    """The sorted repository paths git tracks under `root`, which must be the top of a work tree."""
    try:
        top = _git(root, "rev-parse", "--show-toplevel").strip()
        if os.path.realpath(top) != os.path.realpath(root):
            raise InputError(f"{root} is not the top level of its git work tree ({top})")
        out = _git(root, "ls-files", "-z")
    except OSError as exc:
        raise InputError(f"cannot run git: {exc}") from exc
    return sorted(p for p in out.split("\0") if p)


def load_json(path, label) -> dict:
    """The JSON object in `path`. Raises `InputError`, naming `label`, if there is none."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise InputError(f"{label}: file not found") from None
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise InputError(f"{label}: {exc}") from exc
    if not isinstance(data, dict):
        raise InputError(f"{label}: expected a JSON object")
    return data


def load_text(path, label) -> str:
    """The UTF-8 text in `path`, with its line endings as they are. Raises `InputError`, naming `label`."""
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        raise InputError(f"{label}: file not found") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"{label}: {exc}") from exc


def load_toml(path, label) -> dict:
    """The TOML document in `path`. Raises `InputError`, naming `label`, if it cannot be read."""
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise InputError(f"{label}: file not found") from None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise InputError(f"{label}: {exc}") from exc


def check_tree(root, lockfile=None, swift_resolved=None) -> TreeReport:
    """Check the committed tree under `root`. With `lockfile`, check that file instead of LOCKFILE,
    and with `swift_resolved`, that file instead of SWIFT_RESOLVED.

    Raises `InputError` for input that cannot be checked.
    """
    tracked = tracked_files(root)
    root_package = load_json(_path(root, PACKAGE_JSON), PACKAGE_JSON)
    workspace_dirs = _workspace_dirs(root_package)
    workspaces = {d: load_json(_path(root, f"{d}/{PACKAGE_JSON}"), f"{d}/{PACKAGE_JSON}")
                  for d in workspace_dirs}

    package_files = _named(tracked, PACKAGE_JSON)
    packages = {rel: load_json(_path(root, rel), rel) for rel in package_files}
    problems = _package_problems(packages, {PACKAGE_JSON} | {f"{d}/{PACKAGE_JSON}" for d in workspace_dirs})
    try:
        problems += override_problems(root_package, workspaces)  # each problem names its file
    except InputError as exc:
        raise InputError(f"{PACKAGE_JSON}: {exc}") from exc

    problems += [f"{rel}: only the root {LOCKFILE} may exist; npm workspaces use one lockfile"
                 for rel in tracked if posixpath.basename(rel) in LOCKFILE_NAMES and rel != LOCKFILE]
    if lockfile is None:
        label = LOCKFILE
        lock = load_json(_path(root, LOCKFILE), LOCKFILE) if LOCKFILE in tracked else None
        if lock is None:
            problems.append(f"{LOCKFILE}: not in the committed tree; the Lockfiles workflow generates it")
    else:
        label = lockfile
        lock = load_json(lockfile, lockfile)
    if lock is not None:
        problems += [f"{label}: {p}" for p in lockfile_problems(lock, root_package, workspaces)]

    foundry_files = _named(tracked, FOUNDRY_CONFIG)
    for rel in foundry_files:
        if posixpath.dirname(rel) == "":
            problems.append(f"{rel}: a Foundry project must be in a directory below the repository root")
            continue
        config = load_toml(_path(root, rel), rel)
        problems += [f"{rel}: {p}" for p in config_problems(config, posixpath.dirname(rel))]

    problems += _kotlin_problems(root, tracked)
    swift_label = SWIFT_RESOLVED if swift_resolved is None else swift_resolved
    problems += _swift_problems(root, tracked, swift_resolved)
    return TreeReport(problems, package_files, label, foundry_files, swift_label)


def _kotlin_problems(root, tracked):
    """ports/kotlin/apt-packages.txt pins exactly `KOTLIN_APT_PACKAGES`, one exact version each, and
    ports/kotlin/maven-jars.txt pins exactly `KOTLIN_MAVEN_JARS`, each by SHA-256."""
    return (_pin_file_problems(root, tracked, KOTLIN_APT, apt_pin_problems, apt_names,
                               KOTLIN_APT_PACKAGES, "packages")
            + _pin_file_problems(root, tracked, KOTLIN_MAVEN, maven_pin_problems, maven_paths,
                                 KOTLIN_MAVEN_JARS, "jars"))


def _pin_file_problems(root, tracked, rel, line_problems, entries, expected, kind):
    """`rel` is committed, `line_problems` accepts it, and `entries` lists exactly `expected`."""
    if rel not in tracked:
        return [f"{rel}: not in the committed tree"]
    text = load_text(_path(root, rel), rel)
    problems = [f"{rel}: {p}" for p in line_problems(text)]
    found = set(entries(text))
    problems += [f"{rel}: {entry} is missing; the Kotlin port needs it (tools/deps/README.md)"
                 for entry in sorted(expected - found)]
    problems += [f"{rel}: {entry} is not one of the Kotlin port's {kind} (tools/deps/README.md)"
                 for entry in sorted(found - expected)]
    return problems


def _swift_problems(root, tracked, swift_resolved):
    """Package.swift requires each package with exact:, and Package.resolved (or `swift_resolved`)
    pins exactly those packages."""
    if SWIFT_MANIFEST not in tracked:
        return [f"{SWIFT_MANIFEST}: not in the committed tree"]
    manifest = load_text(_path(root, SWIFT_MANIFEST), SWIFT_MANIFEST)
    try:
        problems = [f"{SWIFT_MANIFEST}: {p}" for p in swift_requirement_problems(manifest)]
    except InputError as exc:
        raise InputError(f"{SWIFT_MANIFEST}: {exc}") from exc
    if swift_resolved is not None:
        label, resolved = swift_resolved, load_json(swift_resolved, swift_resolved)
    elif SWIFT_RESOLVED in tracked:
        label, resolved = SWIFT_RESOLVED, load_json(_path(root, SWIFT_RESOLVED), SWIFT_RESOLVED)
    else:
        return problems + [f"{SWIFT_RESOLVED}: not in the committed tree; the Lockfiles workflow generates it"]
    return problems + [f"{label}: {p}" for p in swift_pin_problems(manifest, resolved)]


def _package_problems(packages, expected):
    problems = [f"{rel}: not the root {PACKAGE_JSON} or one of its workspaces, so {LOCKFILE} does not pin it"
                for rel in sorted(set(packages) - expected)]
    problems += [f"{rel}: not in the committed tree" for rel in sorted(expected - set(packages))]
    for rel, package in sorted(packages.items()):
        try:
            specs = dependency_specs(package)
        except InputError as exc:
            raise InputError(f"{rel}: {exc}") from exc
        problems += [f"{rel}: {section}.{name} is {spec!r}, not an exact version"
                     for section, name, spec in specs if not is_exact_version(spec)]
    found = declarations(packages)
    for name in version_conflicts(packages):
        specs = "; ".join(f"{spec} in {', '.join(paths)}" for spec, paths in found[name].items())
        problems.append(f"{PACKAGE_JSON} files: {name} has different specs: {specs}")
    return problems


def _workspace_dirs(root_package):
    dirs = root_package.get("workspaces", [])
    if not isinstance(dirs, list):
        raise InputError(f"{PACKAGE_JSON}: workspaces must be a list of directories")
    for d in dirs:
        if not isinstance(d, str) or d.startswith("/") or any(p in ("", ".", "..") for p in d.split("/")):
            raise InputError(f"{PACKAGE_JSON}: workspace {d!r} is not a normalised relative directory")
    return dirs


def _named(tracked, basename):
    return [p for p in tracked if posixpath.basename(p) == basename]


def _path(root, rel):
    return os.path.join(root, *rel.split("/"))


def _git(root, *args):
    result = subprocess.run(["git", "-C", root, *args], capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise InputError(f"{root} is not a git work tree: {detail}")
    return result.stdout.decode("utf-8")
