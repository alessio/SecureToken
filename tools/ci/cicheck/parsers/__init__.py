"""Suite-output parsers (spec #22): `parse(parser_name, text, exit_code) -> Result`.

ANSI escape sequences are stripped, then the named parser reads the lines. `Result.compared` is a
JSON-compatible dict that is compared exactly with the stated baseline; `Result.info` is printed
but never compared. When the summary is missing or ambiguous, `compared` is
`{"exit": <code>, "unparsed": true}`: a parser never guesses. Parsers that name failing tests
also put `failing`, the sorted distinct ids of the failed tests, in `compared`. The nightly
parsers (#23) name every property or mutant in their own sorted lists instead, and `echidna`
keeps `exit` in `info`.

`schema(name)` gives each key of a parser's `compared` with the values it may hold; the registry
checks `expect` and `observed` against it. A Field with `names` set is a list of names (`failing`,
and the nightly parsers' lists), which policy rule 2 reads to tell a precise gap from a coarse one
(#41). tools/ci/README.md documents every parser.
"""
from types import MappingProxyType

from . import (cargo, console_e2e, e2e_result, echidna, exit_only, forge, fuzz_json, kotlin,
               mutants, node_test, solc_compile, xctest)
from ._common import Field, Result, strip_ansi, unparsed

__all__ = ["NAMES", "Field", "Result", "parse", "schema", "strip_ansi", "unparsed"]

_MODULES = MappingProxyType({
    "forge": forge,
    "node-test": node_test,
    "e2e-result": e2e_result,
    "fuzz-json": fuzz_json,
    "solc-compile": solc_compile,
    "cargo": cargo,
    "kotlin": kotlin,
    "xctest": xctest,
    "console-e2e": console_e2e,
    "exit-only": exit_only,
    "echidna": echidna,
    "mutants": mutants,
})
NAMES = frozenset(_MODULES)


def _module(name):
    try:
        return _MODULES[name]
    except (KeyError, TypeError):
        raise ValueError(f"unknown parser {name!r}; known: {', '.join(sorted(NAMES))}") from None


def schema(name: str):
    """The keys of parser `name`'s `compared`, each with the Field its value must match."""
    return MappingProxyType(dict(_module(name).SCHEMA))


def parse(parser_name: str, text: str, exit_code: int) -> Result:
    """Parse a suite's combined output `text` and `exit_code` with parser `parser_name`."""
    module = _module(parser_name)
    if not isinstance(exit_code, int) or isinstance(exit_code, bool):
        raise TypeError(f"exit_code must be an int, not {type(exit_code).__name__}")
    return module.parse(strip_ansi(text).splitlines(), exit_code)
