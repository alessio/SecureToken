"""Echidna's text report (`echidna ... --format text`), for the nightly `echidna` job (#23).

Reads the final report's property lines: `echidna_<name>: passing`, and `echidna_<name>:
failed!💥` followed by its call sequence. `compared` holds `passing` and `failed`, the sorted
property names; a call sequence, a seed or a coverage count never enters it.

Echidna exits non-zero by design here, because the `echidna_reach_*` properties fail to show their
states were reached, so `exit` is in `info`, not in `compared`. The unparsed form still holds it.
`info` also holds the report's `Seed`, when it prints one, to reproduce the run.

Unparsed when no property line is found (the run stopped before its report), when a property is
listed twice, or when a status is neither `passing` nor `failed…`: for example `could not
evaluate`, which no real log has shown yet.
"""
import re

from ._common import Result, sorted_names, unparsed

PROPERTIES = sorted_names("Echidna property names (echidna_...)", r"echidna_\w+")
SCHEMA = {"passing": PROPERTIES, "failed": PROPERTIES}

_PROPERTY = re.compile(r"^(echidna_\w+):\s*(.*?)\s*$")
_SEED = re.compile(r"^Seed:\s*(-?\d+)\s*$")


def parse(lines, exit_code):
    status = {}
    seed = None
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
        m = _SEED.match(line)
        if m:
            seed = int(m.group(1))
    if not status:
        return unparsed(exit_code)
    info = {"exit": exit_code}
    if seed is not None:
        info["seed"] = seed
    return Result({"passing": sorted(n for n, s in status.items() if s == "passing"),
                   "failed": sorted(n for n, s in status.items() if s == "failed")}, info)
