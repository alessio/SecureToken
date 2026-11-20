"""contracts/run_mutants.py, run as imported except E1's pattern (S1.3c, #40), for the nightly
`mutants` job (#23).

Reads the runner's result lines, one per mutant:
- `KILLED  <id> <description> by <tests>` and `SURVIVED <id> <description>`;
- `<id> <description>: pattern count N, skipped`, when the mutant's pattern does not occur exactly
  once in the token, so the runner never applied it.

`compared` holds `exit`, and `killed`, `survived` and `skipped`, each the sorted mutant ids (`E1`,
`E2`, ...). `info` holds the tests each kill names (`killed_by`, empty for a kill by timeout) and
each skipped pattern's count (`pattern_counts`).

The runner counts a mutant as killed when `FAIL` or `TIMEOUT` appears in forge's output, so a
mutant that does not compile is reported as SURVIVED (#8). This parser reports what the runner
prints. The runner prints no forge output, so its log cannot show whether a survivor compiled.
Until S2.4 (#8) makes a compile failure distinguishable from a survival, a survival rests on a
static argument that the mutant compiles, as the Adviser's decision on #37 gives for E6, which
S1.4 (#6) cites.

Unparsed when no result line is found, when a mutant has more than one result, or when a `KILLED`
or `SURVIVED` line does not name a mutant id.
"""
import re

from ._common import EXIT, Result, sorted_names, unparsed

IDS = sorted_names("mutant ids (E1, E2, ...)", r"E\d+")
SCHEMA = {"exit": EXIT, "killed": IDS, "survived": IDS, "skipped": IDS}

_RESULT = re.compile(r"^(KILLED|SURVIVED)\b(.*)$")
_ID = re.compile(r"^\s*(E\d+)\b")
_SKIPPED = re.compile(r"^(E\d+)\b.*: pattern count (\d+), skipped\s*$")


def parse(lines, exit_code):
    outcome = {}
    killed_by = {}
    pattern_counts = {}
    for line in lines:
        m = _RESULT.match(line)
        if m:
            kind, rest = m.groups()
            mutant = _ID.match(rest)
            if mutant is None or mutant.group(1) in outcome:
                return unparsed(exit_code)
            mutant = mutant.group(1)
            outcome[mutant] = kind.lower()
            if kind == "KILLED":
                _, by, tests = rest.rpartition(" by ")
                killed_by[mutant] = tests.strip() if by else ""
            continue
        m = _SKIPPED.match(line)
        if m:
            mutant = m.group(1)
            if mutant in outcome:
                return unparsed(exit_code)
            outcome[mutant] = "skipped"
            pattern_counts[mutant] = int(m.group(2))
    if not outcome:
        return unparsed(exit_code)
    return Result({"exit": exit_code,
                   "killed": sorted(i for i, o in outcome.items() if o == "killed"),
                   "survived": sorted(i for i, o in outcome.items() if o == "survived"),
                   "skipped": sorted(i for i, o in outcome.items() if o == "skipped")},
                  {"killed_by": killed_by, "pattern_counts": pattern_counts})
