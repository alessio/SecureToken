"""Line-based lint for GitHub Actions workflows (standard library only).

Four rules (specs #17 and #182; CLAUDE.md sections 3 and 4):

- Every ``uses:`` is pinned to a full commit SHA, with the version as a comment:
  ``uses: actions/checkout@<40 lower-case hex> # v5``. Local actions (``./...``) are exempt.
- Every workflow declares ``permissions:`` at the top level (column 0).
- Only the workflows in ``MEMO_CACHE_WORKFLOWS`` may restore the shared memo cache. No other
  workflow mentions ``MEMO_CACHE_DIR``, or has an ``actions/cache`` step (including
  ``actions/cache/restore``) whose ``key`` or ``restore-keys`` contains ``memo-``.
- Across all workflows, each action has one pin: the same SHA and the same version comment.

The rules read lines, not YAML, so they need no parser. Comment lines are ignored, except
that ``MEMO_CACHE_DIR`` is rejected on any line. Each problem names its line.
"""
import re
from pathlib import Path

PINNED_USES = re.compile(
    r"^\s*(-\s+)?uses:\s+[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}\s+#\s*v\d+(\.\d+)*\s*$")
MEMO_CACHE_WORKFLOWS = frozenset({"nightly.yml"})

_USES = re.compile(r"""(?:^|[\s{,])["']?uses["']?\s*:\s*["']?(\S*)""")
_TOP_LEVEL_PERMISSIONS = re.compile(r"^permissions:", re.MULTILINE)
_PIN = re.compile(r"uses:\s+([^/\s]+/[^/@\s]+)[^@\s]*@([0-9a-f]{40}\s+#\s*v[\d.]+)")
_LIST_ITEM = re.compile(r"^(\s*)-(?:\s|$)")
_CACHE_USES = re.compile(r"""uses["']?\s*:\s*["']?actions/cache(?:/restore|/save)?@""")
_CACHE_FIELD = re.compile(r"""(?:^|[\s{,])["']?(key|restore-keys)["']?\s*:(.*)""")


def uses_problems(text: str) -> list:
    """One problem per ``uses:`` line that is neither SHA-pinned with a version comment nor local."""
    problems = []
    for n, line in _code_lines(text):
        m = _USES.search(line)
        if m is None or m.group(1).startswith("./") or PINNED_USES.match(line):
            continue
        problems.append(f"line {n}: pin to a full commit SHA with a version comment, "
                        f"as in `uses: actions/checkout@<40 hex> # v5`: {line.strip()}")
    return problems


def permissions_problems(text: str) -> list:
    """A problem unless the workflow has a top-level ``permissions:`` line."""
    if _TOP_LEVEL_PERMISSIONS.search(text):
        return []
    return ["no top-level `permissions:` line; declare the least the workflow needs, "
            "as in `permissions: {contents: read}`"]


def memo_cache_problems(text: str) -> list:
    """Problems for any line that mentions MEMO_CACHE_DIR or restores a memo-* Actions cache."""
    lines = text.splitlines()
    found = {}
    for n, line in enumerate(lines, 1):
        if "MEMO_CACHE_DIR" in line:
            found[n] = f"line {n}: mentions MEMO_CACHE_DIR"
    for start, end in _list_items(lines):
        if not any(_CACHE_USES.search(line) for _, line in _code_lines_in(lines, start, end)):
            continue
        for n, field, value in _cache_fields(lines, start, end):
            if "memo-" in value:
                found.setdefault(n, f"line {n}: an actions/cache step restores the memo cache "
                                    f"(`{field}` contains `memo-`); only "
                                    f"{', '.join(sorted(MEMO_CACHE_WORKFLOWS))} may "
                                    "(CLAUDE.md section 4)")
    return [found[n] for n in sorted(found)]


def pin_consistency_problems(texts: dict) -> list:
    """One problem per action repository that has more than one pin across ``texts``.

    ``texts`` maps a workflow's file name to its text. A pin is the SHA with its version comment.
    ``actions/cache`` and ``actions/cache/restore`` share a repository, so they share a pin.
    GitHub ignores the letter case of a repository's name, and so does this rule.
    """
    pins = {}
    for name in sorted(texts):
        for n, line in _code_lines(texts[name]):
            m = _PIN.search(line)
            if m:
                pin = " ".join(m.group(2).replace("#", "# ").split())
                pins.setdefault(m.group(1).lower(), {}).setdefault(pin, []).append(f"{name}:{n}")
    return [f"{action} has {len(found)} pins; use one: "
            + "; ".join(f"{pin} ({', '.join(places)})" for pin, places in found.items())
            for action, found in sorted(pins.items()) if len(found) > 1]


def lint(name: str, text: str) -> list:
    """Every rule that applies to the workflow file ``name`` (a base name such as ``ci.yml``)."""
    problems = uses_problems(text) + permissions_problems(text)
    if name not in MEMO_CACHE_WORKFLOWS:
        problems += memo_cache_problems(text)
    return problems


def workflow_files(root) -> list:
    """The ``*.yml`` and ``*.yaml`` files in ``<root>/.github/workflows``, sorted by name."""
    wf = Path(root) / ".github" / "workflows"
    return sorted([*wf.glob("*.yml"), *wf.glob("*.yaml")], key=lambda p: p.name)


def _is_code(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _code_lines(text: str):
    return [(n, line) for n, line in enumerate(text.splitlines(), 1) if _is_code(line)]


def _code_lines_in(lines, start, end):
    return [(i + 1, lines[i]) for i in range(start, end) if _is_code(lines[i])]


def _list_items(lines):
    """(start, end) line ranges of every YAML list item, such as a step, nested ones included.

    An item runs from its ``-`` line to the next code line indented no deeper than the ``-``.
    """
    items = []
    for i, line in enumerate(lines):
        m = _LIST_ITEM.match(line)
        if m is None or not _is_code(line):
            continue
        end = next((j for j in range(i + 1, len(lines))
                    if _is_code(lines[j]) and _indent(lines[j]) <= len(m.group(1))), len(lines))
        items.append((i, end))
    return items


def _cache_fields(lines, start, end):
    """(line number, field, value) for each ``key`` or ``restore-keys`` in lines[start:end].

    The value is the rest of the field's line plus any deeper-indented lines that follow,
    which covers block scalars and lists such as ``restore-keys: |``.
    """
    fields = []
    for n, line in _code_lines_in(lines, start, end):
        m = _CACHE_FIELD.search(line)
        if m is None:
            continue
        value = [m.group(2)]
        for _, more in _code_lines_in(lines, n, end):
            if _indent(more) <= _indent(line):
                break
            value.append(more)
        fields.append((n, m.group(1), "\n".join(value)))
    return fields
