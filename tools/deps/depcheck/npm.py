"""npm pin checks: exact versions in every package.json, and one lockfile that pins them all.

A package.json declares its dependencies in `CHECKED_SECTIONS`. `peerDependencies` are ranges
by design and are not checked. Every check returns a list; an empty list means it passed.
"""
import re

from depcheck.errors import InputError

CHECKED_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies")
LOCKFILE_VERSION = 3
REGISTRY = "https://registry.npmjs.org/"

# MAJOR.MINOR.PATCH with an optional -prerelease, as semver 2.0.0 defines them: no leading
# zeros in numbers, and dot-separated, non-empty pre-release identifiers. No build metadata.
# Digits are ASCII only (re.ASCII): npm reads a spec with any other digit as a dist-tag.
_NUMBER = r"(?:0|[1-9]\d*)"
_PRERELEASE_ID = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
_EXACT_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}(?:-{_PRERELEASE_ID}(?:\.{_PRERELEASE_ID})*)?",
                            re.ASCII)


def is_exact_version(spec) -> bool:
    """True if `spec` is one exact version, such as "5.0.2" or "1.0.0-rc.1"."""
    return isinstance(spec, str) and _EXACT_VERSION.fullmatch(spec) is not None


def dependency_specs(package_json: dict) -> list:
    """(section, name, spec) for every dependency in `CHECKED_SECTIONS`, in file order.

    Raises `InputError` if `package_json` or one of those sections is not a JSON object.
    """
    if not isinstance(package_json, dict):
        raise InputError("a package.json must be a JSON object")
    found = []
    for section in CHECKED_SECTIONS:
        deps = package_json.get(section, {})
        if not isinstance(deps, dict):
            raise InputError(f"{section} must be a JSON object of name -> version")
        found += [(section, name, spec) for name, spec in deps.items()]
    return found


def floating_specs(package_json: dict) -> list:
    """The sorted dependency names whose spec is not an exact version."""
    return sorted({name for _, name, spec in dependency_specs(package_json) if not is_exact_version(spec)})


def declarations(packages: dict) -> dict:
    """name -> {spec: [paths that declare it]} over `packages` (path -> package.json), in path order.

    A spec that is not a string is keyed by a description of it, so it never equals a version.
    """
    found = {}
    for path in sorted(packages):
        for _, name, spec in dependency_specs(packages[path]):
            owners = found.setdefault(name, {}).setdefault(_spec_key(spec), [])
            if path not in owners:
                owners.append(path)
    return found


def version_conflicts(packages: dict) -> list:
    """The sorted dependency names whose spec differs between the package.json files in `packages`."""
    return sorted(name for name, specs in declarations(packages).items() if len(specs) > 1)


def lockfile_problems(lock: dict, root: dict, workspaces: dict) -> list:
    """Why `lock` does not pin the root package.json `root` and its `workspaces` (path -> package.json).

    - `lockfileVersion` is 3, and `packages[""].workspaces` equals the root's `workspaces`.
    - Every direct dependency of the root and of each workspace has one entry, at the root
      (`node_modules/<name>`), whose `version` is its spec, and no nested copy.
    - Every other entry has a `resolved` URL under `REGISTRY` and an `integrity` value, except the
      root, the workspace directories, and links (`"link": true`) to a workspace directory.
    """
    if not isinstance(lock, dict):
        raise InputError("a lockfile must be a JSON object")
    problems = []
    version = lock.get("lockfileVersion")
    if type(version) is not int or version != LOCKFILE_VERSION:
        problems.append(f"lockfileVersion is {version!r}; expected {LOCKFILE_VERSION}")
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        problems.append('there is no "packages" object, where a lockfile v3 records every package')
        return problems

    root_entry = packages.get("")
    locked = root_entry.get("workspaces") if isinstance(root_entry, dict) else None
    if locked != root.get("workspaces"):
        problems.append(f'packages[""].workspaces is {locked!r}; the root package.json has '
                        f"{root.get('workspaces')!r}")
    owners = {"package.json": root, **{f"{d}/package.json": p for d, p in workspaces.items()}}
    problems += _direct_dependency_problems(packages, declarations(owners))
    problems += _source_problems(packages, set(workspaces))
    return problems


def _spec_key(spec):
    return spec if isinstance(spec, str) else f"<{type(spec).__name__} {spec!r}>"


def _direct_dependency_problems(packages, direct):
    problems = []
    for name in sorted(direct):
        key = "node_modules/" + name
        entry = packages.get(key)
        if not isinstance(entry, dict):
            declared_by = ", ".join(p for paths in direct[name].values() for p in paths)
            problems.append(f"{key}: missing; {name} is a direct dependency of {declared_by}")
        else:
            for spec, declared_by in direct[name].items():
                if entry.get("version") != spec:
                    problems.append(f"{key}: version {entry.get('version')!r} is not the spec "
                                    f"{spec!r} in {', '.join(declared_by)}")
        for nested in sorted(k for k in packages if k.endswith("/" + key)):
            problems.append(f"{nested}: a second copy of the direct dependency {name}; "
                            f"its only copy must be {key}")
    return problems


def _source_problems(packages, workspace_dirs):
    problems = []
    for key in sorted(packages):
        if key == "" or key in workspace_dirs:
            continue
        entry = packages[key]
        if not isinstance(entry, dict):
            problems.append(f"{key}: the entry is not a JSON object")
            continue
        if entry.get("link") is True:
            if entry.get("resolved") not in workspace_dirs:
                problems.append(f"{key}: links to {entry.get('resolved')!r}, which is not a workspace")
            continue
        resolved = entry.get("resolved")
        if not (isinstance(resolved, str) and resolved.startswith(REGISTRY)):
            problems.append(f"{key}: resolved {resolved!r} is not under {REGISTRY}")
        integrity = entry.get("integrity")
        if not (isinstance(integrity, str) and integrity.strip()):
            problems.append(f"{key}: no integrity hash")
    return problems
