"""Resolve a relative path reference inside the repository, without running the code that holds it.

A reference is a base directory (repository-relative, "" for the root) and the path components
the code joins onto it, for example `path.join(here, '..', 'contracts', 'src', 'T.sol')` with
`here` = the file's directory. Joining is lexical, like Node's `path.join`: empty and `.`
segments are ignored and `..` removes one segment.
"""
import os


class UnresolvedReference(ValueError):
    """The reference climbs above the repository root, or does not name a recorded file."""


def join_reference(base: str, components) -> str:
    """Apply `components` to `base` and return the normalised repository-relative POSIX path.

    A component may hold several `/`-separated segments. Raises `UnresolvedReference` if the
    base is not a normalised relative path, a component is absolute, a `..` climbs above the
    repository root, or the result is the root itself.
    """
    if base and (base.startswith("/") or any(s in ("", ".", "..") for s in base.split("/"))):
        raise UnresolvedReference(f"base {base!r} is not a normalised relative path")
    parts = base.split("/") if base else []
    for component in components:
        if component.startswith("/"):
            raise UnresolvedReference(f"component {component!r} is absolute")
        for segment in component.split("/"):
            if segment in ("", "."):
                continue
            if segment == "..":
                if not parts:
                    raise UnresolvedReference(
                        f"{'/'.join(components)!r} from {base or '.'!r} climbs above the repository root")
                parts.pop()
            else:
                parts.append(segment)
    if not parts:
        raise UnresolvedReference(f"{'/'.join(components)!r} from {base or '.'!r} is the repository root")
    return "/".join(parts)


def resolve_reference(root, base: str, components, targets) -> str:
    """`join_reference`, then require a regular file under `root` that is one of `targets`.

    `targets` is the set of repository paths the import manifest records.
    """
    rel = join_reference(base, components)
    if not os.path.isfile(os.path.join(root, *rel.split("/"))):
        raise UnresolvedReference(f"{rel!r} is not a file in the repository")
    if rel not in targets:
        raise UnresolvedReference(f"{rel!r} is not recorded in the import manifest")
    return rel
