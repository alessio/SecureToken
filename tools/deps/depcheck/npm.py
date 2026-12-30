"""npm pin checks: exact versions in every package.json, one lockfile that pins them all, and
exact, scoped overrides that the lockfile resolves (S1.2c, #52).

A package.json declares its dependencies in `CHECKED_SECTIONS`. `peerDependencies` are ranges
by design and are not checked. Every check returns a list; an empty list means it passed.
"""
import json
import re

from depcheck.errors import InputError

CHECKED_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies")
LOCKFILE_VERSION = 3
# Lockfile flags that no entry may have (S1.5d, #51), and why.
HIDDEN_FLAGS = {
    "hasShrinkwrap": "its npm-shrinkwrap.json pins packages that this check and Dependabot cannot see",
    "inBundle": "it ships inside its parent's tarball, so it cannot be checked, overridden or updated",
    "hasInstallScript": "it runs its own code at every npm ci",
}
REGISTRY = "https://registry.npmjs.org/"
PACKAGE_JSON = "package.json"
NODE_MODULES = "node_modules"
# The sections of a lockfile entry that a parent of an override must list the package in (rule 4).
RESOLVED_SECTIONS = ("dependencies", "optionalDependencies")

# MAJOR.MINOR.PATCH with an optional -prerelease, as semver 2.0.0 defines them: no leading
# zeros in numbers, and dot-separated, non-empty pre-release identifiers. No build metadata.
# Digits are ASCII only (re.ASCII): npm reads a spec with any other digit as a dist-tag.
_NUMBER = r"(?:0|[1-9]\d*)"
_PRERELEASE_ID = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
_EXACT_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}(?:-{_PRERELEASE_ID}(?:\.{_PRERELEASE_ID})*)?",
                            re.ASCII)

# A bare package name: an optional @scope/ and a name, each of URL-safe characters, not starting with
# "." or "_". No @version selector, so "solc@0.8.24", ".", "" and "$tmp" are not names.
_NAME_PART = r"[A-Za-z0-9~-][A-Za-z0-9._~-]*"
_PACKAGE_NAME = re.compile(rf"(?:@{_NAME_PART}/)?{_NAME_PART}", re.ASCII)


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


def override_entries(package_json: dict) -> list:
    """The sorted (parent, package, version) triples of the well-formed overrides in `package_json`.

    Well-formed is the form of rule 2 (tools/deps/README.md, "Overrides"):
    `"overrides": {"<parent>": {"<package>": "<exact version>"}}`, where both names are bare
    package names. `[]` when there is no `overrides`. Raises `InputError` if `package_json` or its
    `overrides` is not a JSON object. Every other shape is left out, for `override_problems`.
    """
    return sorted((parent, package, version)
                  for parent, packages in _overrides(package_json).items()
                  if _is_package_name(parent) and isinstance(packages, dict)
                  for package, version in packages.items()
                  if _is_package_name(package) and is_exact_version(version))


def override_problems(root: dict, workspaces: dict) -> list:
    """Why the overrides of the root package.json `root` and its `workspaces` (path -> package.json)
    break rules 1 to 3 of tools/deps/README.md ("Overrides"). Each problem names its file.

    1. Only the root has `overrides`: npm ignores a workspace's, so any is reported.
    2. Each override is `{"<parent>": {"<package>": "<exact version>"}}`, with bare package names.
       A global override, a "." key, a selector, a `$` reference or any other inexact version,
       deeper nesting and an empty parent object are reported.
    3. `<package>` is not a direct dependency of the root or of a workspace.

    Raises `InputError` if a package.json, one of its dependency sections or the root's
    `overrides` is not a JSON object.
    """
    problems = [f"{d}/{PACKAGE_JSON}: has overrides, which npm ignores outside the root {PACKAGE_JSON}; "
                f"put them in the root {PACKAGE_JSON}"
                for d in sorted(workspaces) if "overrides" in _object(workspaces[d], f"{d}/{PACKAGE_JSON}")]
    overrides = _overrides(root)
    owners = {PACKAGE_JSON: root, **{f"{d}/{PACKAGE_JSON}": p for d, p in workspaces.items()}}
    direct = declarations(owners)
    for parent in sorted(overrides):
        problems += [f"{PACKAGE_JSON}: {p}" for p in _parent_problems(parent, overrides[parent], direct)]
    return problems


def unapplied_overrides(lock: dict, root: dict) -> list:
    """The sorted triples of `override_entries(root)` that the lockfile `lock` does not apply, and
    that re-resolving the package by name can apply (Adviser decision 1 on #52).

    A triple is included when some copy of the parent lists the package in its `dependencies` or
    `optionalDependencies`, and the copy that Node resolves from it has another version, or no copy
    resolves. It is left out when the parent has no copy, or does not depend on the package:
    `lockfile_problems` reports those. Raises `InputError` on the same inputs as `lockfile_problems`.
    """
    if not isinstance(lock, dict):
        raise InputError("a lockfile must be a JSON object")
    packages = lock.get("packages")
    packages = packages if isinstance(packages, dict) else {}
    return [(parent, package, version) for parent, package, version in override_entries(root)
            if any(depends and (found is None or _locked_version(packages, found) != version)
                   for _, depends, found in _resolutions(packages, parent, package))]


def lockfile_problems(lock: dict, root: dict, workspaces: dict) -> list:
    """Why `lock` does not pin the root package.json `root` and its `workspaces` (path -> package.json).

    - `lockfileVersion` is 3, and `packages[""].workspaces` equals the root's `workspaces`.
    - Every direct dependency of the root and of each workspace has one entry, at the root
      (`node_modules/<name>`), whose `version` is its spec, and no nested copy.
    - Every other entry has a `resolved` URL under `REGISTRY` and an `integrity` value, except the
      root, the workspace directories, and links (`"link": true`) to a workspace directory.
    - No entry has one of `HIDDEN_FLAGS`: each hides a tree from this check or runs code at `npm ci`.
    - For each of `override_entries(root)` (rule 4): every copy of the parent lists the package in
      its `dependencies` or `optionalDependencies`, and the copy of the package that Node resolves
      from it has the override's version. Node looks in `<parent key>/node_modules/<package>`
      first, then in each enclosing `node_modules`, up to `node_modules/<package>`.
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
    owners = {PACKAGE_JSON: root, **{f"{d}/{PACKAGE_JSON}": p for d, p in workspaces.items()}}
    problems += _direct_dependency_problems(packages, declarations(owners))
    problems += _source_problems(packages, set(workspaces))
    problems += _hidden_problems(packages)
    problems += _override_resolution_problems(packages, override_entries(root))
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


def _hidden_problems(packages):
    return [f"{key or repr(key)}: {flag}: {why}" for key in sorted(packages) if isinstance(packages[key], dict)
            for flag, why in HIDDEN_FLAGS.items() if packages[key].get(flag, False) is not False]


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


def _is_package_name(name) -> bool:
    return isinstance(name, str) and _PACKAGE_NAME.fullmatch(name) is not None


def _object(value, label):
    if not isinstance(value, dict):
        raise InputError(f"{label} must be a JSON object")
    return value


def _overrides(package_json):
    """The `overrides` object of `package_json`, or {} when it has none."""
    _object(package_json, f"a {PACKAGE_JSON}")
    if "overrides" not in package_json:
        return {}
    return _object(package_json["overrides"], "overrides")


def _key(name):
    """`name` as a step in a path such as overrides.solc.tmp, quoted unless it is a bare package name."""
    return name if _is_package_name(name) else json.dumps(name)


def _parent_problems(parent, packages, direct):
    """Rules 2 and 3 for the override `"<parent>": packages` of the root package.json."""
    at = f"overrides.{_key(parent)}"
    if parent == ".":
        return [f'{at}: the "." key is not allowed; each override names one parent and one package']
    if isinstance(packages, str):
        return [f"{at}: a global override retargets every dependent of {parent}; name one parent: "
                f'{{"<parent>": {{"{parent}": "<exact version>"}}}}']
    problems = []
    if not _is_package_name(parent):
        problems.append(f"{at}: the parent must be a bare package name, without an @version selector")
    if not isinstance(packages, dict):
        problems.append(f'{at}: must be an object of one package -> exact version, '
                        f'{{"<package>": "<exact version>"}}; found {packages!r}')
    elif not packages:
        problems.append(f"{at}: an empty parent object overrides nothing")
    else:
        for package in sorted(packages):
            problems += _entry_problems(f"{at}.{_key(package)}", parent, package, packages[package], direct)
    return problems


def _entry_problems(at, parent, package, version, direct):
    """Rules 2 and 3 for the override of `package` under `parent` at `version`."""
    if package == ".":
        return [f'{at}: the "." key is not allowed; it would override {parent} itself']
    problems = []
    if not _is_package_name(package):
        problems.append(f"{at}: the package must be a bare package name, without an @version selector")
    if isinstance(version, dict):
        problems.append(f"{at}: nested overrides are not allowed; the value must be an exact version")
    elif not is_exact_version(version):
        problems.append(f"{at} is {version!r}, not an exact version")
    if package in direct:
        declared_by = ", ".join(p for paths in direct[package].values() for p in paths)
        problems.append(f"{at}: {package} is a direct dependency of {declared_by}; pin it there, "
                        "not with an override")
    return problems


def _installed_name(key):
    """The package name installed at the lockfile key `key`, or None for a key outside node_modules."""
    marker = NODE_MODULES + "/"
    at = key.rfind(marker)
    if at == -1 or (at > 0 and key[at - 1] != "/"):
        return None
    return key[at + len(marker):]


def _resolution_order(key, package):
    """The lockfile keys where Node looks for `package` from the package at `key`, in order:
    `<key>/node_modules/<package>`, then the node_modules of each enclosing directory that is not
    itself a node_modules, up to the root's `node_modules/<package>`."""
    parts = key.split("/")
    order = []
    for n in range(len(parts), -1, -1):
        if n and parts[n - 1] == NODE_MODULES:
            continue
        order.append("/".join(parts[:n] + [NODE_MODULES, package]))
    return order


def _resolutions(packages, parent, package):
    """Rule 4's view of the lockfile `packages` for an override of `package` under `parent`: one
    (copy key, depends, resolved key) for each copy of `parent`, sorted. `depends` says whether the
    copy lists `package` in `RESOLVED_SECTIONS`. The resolved key is the copy of `package` that Node
    resolves from it, or None when it does not depend on `package` or no copy resolves."""
    copies = sorted(k for k, entry in packages.items()
                    if _installed_name(k) == parent and isinstance(entry, dict) and entry.get("link") is not True)
    for key in copies:
        entry = packages[key]
        depends = any(isinstance(entry.get(s), dict) and package in entry[s] for s in RESOLVED_SECTIONS)
        found = next((k for k in _resolution_order(key, package) if k in packages), None) if depends else None
        yield key, depends, found


def _locked_version(packages, key):
    entry = packages.get(key)
    return entry.get("version") if isinstance(entry, dict) else None


def _override_resolution_problems(packages, entries):
    """Rule 4: the lockfile `packages` resolve each (parent, package, version) of `entries`."""
    problems = []
    for parent, package, version in entries:
        override = f"the override of {package} under {parent} ({version!r})"
        resolutions = list(_resolutions(packages, parent, package))
        if not resolutions:
            problems.append(f"{NODE_MODULES}/{parent}: missing; {override} has no parent to apply to")
        for key, depends, found in resolutions:
            if not depends:
                problems.append(f"{key}: does not depend on {package}, so {override} does not apply to it")
            elif found is None:
                problems.append(f"{key}: depends on {package}, but no copy of {package} resolves from it; "
                                f"{override} expects one")
            elif _locked_version(packages, found) != version:
                problems.append(f"{found}: version {_locked_version(packages, found)!r} is not {override}; "
                                f"{key} resolves this copy")
    return problems
