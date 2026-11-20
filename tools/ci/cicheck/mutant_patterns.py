"""The mutation runner's table, checked against the token without Foundry (S1.3c, #40).

`contracts/run_mutants.py` applies a mutant by replacing its pattern in
`contracts/src/TwoFactorToken.sol`, and skips a mutant whose pattern does not occur exactly once
(`pattern count N, skipped`). This module reads the runner's `MUTANTS` table without importing or
running the runner, which starts forge as soon as it is loaded, and checks that each pattern
occurs exactly once, inside the body of the function the mutant is meant to change. A mutant that
moved to another function (such as the shared helper `_checkAuthenticatorSignature`, which
`_authorize` also calls) would still be killed at night, so only this check can tell it apart.

- `load_mutants(runner_source)`: the table, as `Mutant`s, in the runner's order.
- `function_body(source, name)`: the span of a Solidity function's body, `{` to its matching `}`.
- `pattern_problems(mutants, token_source, scopes)`: one line per problem, `[]` when none.

Standard library only. Malformed input raises `ValueError`.
"""
import ast
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

_TABLE = "MUTANTS"
_MUTANT_ID = re.compile(r"(E[0-9]+) ")
_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")


@dataclass(frozen=True)
class Mutant:
    """One row of the runner's table: `(name, pattern, replacement)`, and the id the name starts with."""

    id: str
    name: str
    pattern: str
    replacement: str


def load_mutants(runner_source: str) -> tuple[Mutant, ...]:
    """The single top-level `MUTANTS = [...]` of `runner_source`, read with `ast.literal_eval`.

    Raises ValueError when there is no such assignment or more than one, when the value is not a
    literal list of 3-tuples of `str`, when a name does not start with an id `E<n>` and a space,
    or when an id repeats.
    """
    try:
        module = ast.parse(runner_source)
    except SyntaxError as exc:
        raise ValueError(f"the runner does not parse: {exc}") from None
    bindings = [stmt for stmt in module.body if _binds_table(stmt)]
    if len(bindings) != 1:
        raise ValueError(f"expected one top-level {_TABLE} assignment, found {len(bindings)}")
    (stmt,) = bindings
    if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)):
        raise ValueError(f"line {stmt.lineno}: {_TABLE} is not assigned as `{_TABLE} = [...]`")
    if not isinstance(stmt.value, ast.List):
        raise ValueError(f"line {stmt.lineno}: {_TABLE} is not a literal list")
    try:
        table = ast.literal_eval(stmt.value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError) as exc:
        raise ValueError(f"line {stmt.lineno}: {_TABLE} is not a literal list: {exc}") from None

    mutants = []
    seen = set()
    for n, entry in enumerate(table, 1):
        if not (isinstance(entry, tuple) and len(entry) == 3
                and all(type(field) is str for field in entry)):
            raise ValueError(f"{_TABLE} entry {n} is not a 3-tuple of strings "
                             f"(name, pattern, replacement): {entry!r}")
        name, pattern, replacement = entry
        m = _MUTANT_ID.match(name)
        if m is None:
            raise ValueError(f"{_TABLE} entry {n}: the name does not start with an id E<n> "
                             f"and a space: {name!r}")
        if m.group(1) in seen:
            raise ValueError(f"{_TABLE} entry {n}: the id {m.group(1)} repeats")
        seen.add(m.group(1))
        mutants.append(Mutant(m.group(1), name, pattern, replacement))
    return tuple(mutants)


def function_body(source: str, name: str) -> tuple[int, int]:
    """The offsets `(start, end)` of the body of the Solidity function `name` in `source`.

    `source[start:end]` runs from the `{` that opens the body to its matching `}`. Braces, and
    `function <name>(` itself, count only outside `//` and `/* */` comments and string literals.
    Raises ValueError when `name` is not a Solidity identifier, when `function <name>(` occurs 0
    times or more than once, when the declaration has no body, or when the braces do not balance.
    """
    if not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"{name!r} is not a Solidity identifier")
    code = _mask(source)
    heads = list(re.finditer(r"\bfunction\s+" + re.escape(name) + r"\s*\(", code))
    if len(heads) != 1:
        raise ValueError(f"function {name} is declared {len(heads)} times, expected once")
    start = _body_start(code, heads[0].end(), name)
    depth = 0
    for i in range(start, len(code)):
        if code[i] == "{":
            depth += 1
        elif code[i] == "}":
            depth -= 1
            if depth == 0:
                return start, i + 1
    raise ValueError(f"function {name}: the braces of its body do not balance")


def pattern_problems(mutants: Sequence[Mutant], token_source: str,
                     scopes: Mapping[str, str]) -> list[str]:
    """One line per problem, each starting with the mutant's id; `[]` when there is none.

    `scopes` maps each mutant id to the function it changes. A problem is a pattern that does not
    occur exactly once in `token_source` (the runner skips that mutant), a replacement equal to
    its pattern, a mutant with no entry in `scopes`, a function in `scopes` that the token does
    not define exactly once, or, when the pattern occurs once, a pattern that does not lie
    entirely inside that function's body, strictly between its braces. Every mutant is checked.
    """
    problems = []
    for mutant in mutants:
        count = token_source.count(mutant.pattern)
        if count != 1:
            problems.append(f"{mutant.id}: pattern count {count}, expected 1 "
                            f"(run_mutants.py skips the mutant)")
        if mutant.replacement == mutant.pattern:
            problems.append(f"{mutant.id}: the replacement equals the pattern, "
                            f"so the mutant changes nothing")
        function = scopes.get(mutant.id)
        if function is None:
            problems.append(f"{mutant.id}: no function is named for it; "
                            f"add the function it changes to the table")
            continue
        try:
            start, end = function_body(token_source, function)
        except ValueError as exc:
            problems.append(f"{mutant.id}: {exc}")
            continue
        if count == 1:
            at = token_source.index(mutant.pattern)
            if not (start < at and at + len(mutant.pattern) < end):
                problems.append(f"{mutant.id}: the pattern is not inside the body of "
                                f"function {function}")
    return problems


def _binds_table(stmt) -> bool:
    """True if a top-level statement assigns to MUTANTS, or to a part of it."""
    if isinstance(stmt, ast.Assign):
        targets = stmt.targets
    elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
        targets = [stmt.target]
    else:
        return False
    return any(isinstance(node, ast.Name) and node.id == _TABLE
               for target in targets for node in ast.walk(target))


def _body_start(code: str, i: int, name: str) -> int:
    """The offset of the `{` that opens the body, scanning from just after `function <name>(`."""
    depth = 1  # inside the parameter list
    for j in range(i, len(code)):
        c = code[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and c == "{":
            return j
        elif depth == 0 and c == ";":
            raise ValueError(f"function {name} has no body")
    raise ValueError(f"function {name}: its declaration never opens a body")


def _mask(source: str) -> str:
    """`source` with every comment and string literal blanked, at the same offsets."""
    out = list(source)
    i, n = 0, len(source)
    while i < n:
        if source.startswith("//", i):
            end = source.find("\n", i)
            end = n if end < 0 else end
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            end = n if end < 0 else end + 2
        elif source[i] in "\"'":
            end = i + 1
            while end < n and source[end] != source[i]:
                end += 2 if source[end] == "\\" else 1
            end = min(end + 1, n)
        else:
            i += 1
            continue
        for k in range(i, end):
            if out[k] != "\n":
                out[k] = " "
        i = end
    return "".join(out)
