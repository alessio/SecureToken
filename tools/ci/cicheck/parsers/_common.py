"""What every parser shares: the Result type, the value schema, ANSI stripping, the unparsed form."""
import re
from dataclasses import dataclass, field

# CSI sequences (colours, cursor moves) and OSC sequences (hyperlinks, titles).
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")


@dataclass(frozen=True)
class Result:
    """A parsed suite result. `compared` is compared exactly; `info` is printed, never compared."""

    compared: dict
    info: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Field:
    """One key of a parser's `compared`: what its value must be, and a check for it.

    `names` is true for a list of names (tests, properties or mutants), the lists that policy
    rule 2 reads to tell a precise gap from a coarse one (decision 3 on #37, #41).
    """

    description: str
    check: object  # callable(value) -> bool
    names: bool = False

    def accepts(self, value) -> bool:
        return bool(self.check(value))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


INT = Field("an int", _is_int)
EXIT = INT
COUNT = Field("an int of 0 or more", lambda v: _is_int(v) and v >= 0)
FLAG = Field("true or false", lambda v: isinstance(v, bool))
# Run counts, not names (forge's `invariant_runs`).
SORTED_COUNTS = Field("a sorted list of distinct ints of 0 or more",
                      lambda v: isinstance(v, list) and all(_is_int(x) and x >= 0 for x in v)
                      and v == sorted(set(v)))
FAILING = Field("a sorted list of distinct test ids (strings)",
                lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)
                and v == sorted(set(v)), names=True)


def sorted_names(what: str, pattern: str) -> Field:
    """A list of names: sorted, distinct strings, each matching `pattern` in full."""
    name = re.compile(pattern)
    return Field(f"a sorted list of distinct {what}",
                 lambda v: isinstance(v, list)
                 and all(isinstance(x, str) and name.fullmatch(x) for x in v)
                 and v == sorted(set(v)), names=True)


def one_of(*choices) -> Field:
    return Field("one of " + ", ".join(choices), lambda v: isinstance(v, str) and v in choices)


def strip_ansi(text: str) -> str:
    """`text` without ANSI escape sequences."""
    return _ANSI.sub("", text)


def unparsed(exit_code: int) -> Result:
    """The result of output whose summary is missing or ambiguous: a parser never guesses."""
    return Result({"exit": exit_code, "unparsed": True})


def ids(found) -> list:
    """Failing test ids, sorted and each listed once (a tool may list a failure twice)."""
    return sorted(set(found))


def last(matches):
    """The last regex match in `matches`, or None."""
    found = None
    for m in matches:
        if m is not None:
            found = m
    return found
