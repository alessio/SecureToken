"""Echidna's text report (`echidna ... --format text`), for the nightly `echidna` job (#23).

Reads the final report's property lines: `echidna_<name>: passing`, and `echidna_<name>:
failed!💥` followed by its call sequence. `compared` holds `passing` and `failed`, the sorted
property names; a call sequence, a seed or a coverage count never enters it.

Echidna exits non-zero by design here, because the `echidna_reach_*` properties fail to show their
states were reached, so `exit` is in `info`, not in `compared`. The unparsed form still holds it.
`info` also holds the report's `Seed` and `Total calls`, when it prints them: the seed reproduces
the run, and the calls show the test limit it reached. Echidna 2.4.0's report (#23's first run)
follows each failure with `Reason:`, its call sequence and `Traces:`, all indented or after the
property line, and its worker events print call sequences unindented; none is a property line.

Unparsed when no property line is found (the run stopped before its report), when a property is
listed twice, or when a status is neither `passing` nor `failed…`: for example `could not
evaluate`, which no real log has shown yet.
"""
import re

from ._common import Result, sorted_names, unparsed

PROPERTIES = sorted_names("Echidna property names (echidna_...)", r"echidna_\w+")
SCHEMA = {"passing": PROPERTIES, "failed": PROPERTIES}

_PROPERTY = re.compile(r"^(echidna_\w+):\s*(.*?)\s*$")
_INFO = {"seed": re.compile(r"^Seed:\s*(-?\d+)\s*$"),
         "calls": re.compile(r"^Total calls:\s*(\d+)\s*$")}


def parse(lines, exit_code):
    status = {}
    info = {"exit": exit_code}
    for line in lines:
        m = _PROPERTY.match(line)
        if m:
            name, state = m.groups()
            if name in status:
                return unparsed(exit_code)
            if state == "passing":
                status[name] = "passing"
            elif state.startswith("failed!"):
                status[name] = "failed"
            else:
                return unparsed(exit_code)
            continue
        for key, pattern in _INFO.items():
            m = pattern.match(line)
            if m:
                info[key] = int(m.group(1))
    if not status:
        return unparsed(exit_code)
    return Result({"passing": sorted(n for n, s in status.items() if s == "passing"),
                   "failed": sorted(n for n, s in status.items() if s == "failed")}, info)
