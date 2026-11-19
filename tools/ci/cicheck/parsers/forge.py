"""`forge test` (Foundry).

Reads the last `Ran N test suite(s) in ...: P tests passed, F failed, S skipped (T total tests)`
line, every `[PASS]` line of an `invariant...()` test with `(runs: R, calls: C, reverts: V)`, every
invariant campaign, and every `[FAIL...]` result.

- An invariant campaign is how forge 1.9.0 runs a contract's invariants: together, as one test in
  its summary. It prints a bare `[PASS]`, then `<Contract> invariants:`, one `[PASS] invariant_x`
  line per invariant, and ` <Contract> invariants (runs: R, calls: C, reverts: V)`. Each invariant
  counts as one passed test, as when forge ran them apart, so a deleted invariant lowers `passed`.
  Only a passing campaign has been seen in a real log (#5), so a campaign in any other form is
  unparsed.
- `invariant_runs` is the sorted distinct R of passing invariants only: a failing invariant's R is
  the run in which it broke, which varies.
- `failing` holds `<file>:<Contract>::<signature>`, the suite taken from the latest
  `Ran N tests for <file>:<Contract>` or `Encountered ... in <file>:<Contract>` line. A failing
  invariant or fuzz test may print its counterexample across several lines; its id comes from the
  line that ends with the signature and the gas or run statistics. A test listed inline and again
  under `Failing tests:` counts once.

Unparsed when the summary is missing, its totals do not add up, a `[FAIL` result names no test or
no suite, the number of failing tests differs from F, or a bare `[PASS]` does not start a passing
campaign as above.
"""
import re

from ._common import COUNT, EXIT, FAILING, SORTED_COUNTS, Result, ids, unparsed

SCHEMA = {"exit": EXIT, "passed": COUNT, "failed": COUNT, "skipped": COUNT,
          "invariant_runs": SORTED_COUNTS, "failing": FAILING}

_SUMMARY = re.compile(
    r"^Ran (\d+) test suites? in .*?: (\d+) tests? passed, (\d+) failed, (\d+) skipped "
    r"\((\d+) total tests?\)\s*$")
_SUITE = re.compile(r"^(?:Ran \d+ tests? for|Encountered \d+ failing tests? in) (\S+:\S+)\s*$")
_INVARIANT_PASS = re.compile(
    r"^\[PASS\] invariant\w*\(\S*\) \(runs: (\d+), calls: \d+, reverts: \d+(?:, [^()]*)?\)\s*$")
# A passing invariant campaign (forge 1.9.0): a bare [PASS], its title, its invariants, its statistics.
_CAMPAIGN_START = re.compile(r"^\[PASS\]\s*$")
_CAMPAIGN_TITLE = re.compile(r"^(\w+) invariants:\s*$")
_CAMPAIGN_MEMBER = re.compile(r"^\[PASS\] invariant\w*\s*$")
_CAMPAIGN_STATS = re.compile(
    r"^\s*(\w+) invariants \(runs: (\d+), calls: \d+, reverts: \d+(?:, [^()]*)?\)\s*$")
# The end of a result: the test's signature, then its gas or its run statistics.
_RESULT_TAIL = re.compile(
    r"(?:^|\s)([A-Za-z_$][\w$]*\(\S*\)) \((?:gas: \d+|runs: \d+(?:, [^()]*)?)\)\s*$")
# A line that starts another result or section: a [FAIL block must name its test before one.
_BOUNDARY = re.compile(r"^(?:\[(?:PASS|FAIL|SKIP)|Ran \d|Suite result:|Encountered |Failing tests:)")


def parse(lines, exit_code):
    summary = None
    suite = None
    invariant_runs = set()
    failing = []
    campaign_extra = 0  # the invariants of each campaign, less the one test forge counts it as
    i = 0
    while i < len(lines):
        line = lines[i]
        if _CAMPAIGN_START.match(line):
            campaign = _campaign(lines, i)
            if campaign is None:
                return unparsed(exit_code)
            i, members, runs = campaign
            campaign_extra += members - 1
            invariant_runs.add(runs)
            i += 1
            continue
        m = _SUMMARY.match(line)
        if m:
            summary = m
        m = _SUITE.match(line)
        if m:
            suite = m.group(1)
        m = _INVARIANT_PASS.match(line)
        if m:
            invariant_runs.add(int(m.group(1)))
        if line.startswith("[FAIL"):
            end = _result_end(lines, i)
            if end is None or suite is None:
                return unparsed(exit_code)
            failing.append(f"{suite}::{_RESULT_TAIL.search(lines[end]).group(1)}")
            i = end
        i += 1

    if summary is None:
        return unparsed(exit_code)
    _suites, passed, failed, skipped, total = (int(g) for g in summary.groups())
    failing = ids(failing)
    if passed + failed + skipped != total or len(failing) != failed:
        return unparsed(exit_code)
    passed += campaign_extra
    return Result({"exit": exit_code, "passed": passed, "failed": failed, "skipped": skipped,
                   "invariant_runs": sorted(invariant_runs), "failing": failing},
                  {"suites": _suites, "total": total})


def _campaign(lines, start):
    """(index of its statistics line, invariants, R) for the passing campaign at `start`, or None."""
    title = _CAMPAIGN_TITLE.match(lines[start + 1]) if start + 1 < len(lines) else None
    if title is None:
        return None
    members = 0
    for j in range(start + 2, len(lines)):
        if _CAMPAIGN_MEMBER.match(lines[j]):
            members += 1
            continue
        stats = _CAMPAIGN_STATS.match(lines[j])
        if stats is None or stats.group(1) != title.group(1) or members == 0:
            return None
        return j, members, int(stats.group(2))
    return None


def _result_end(lines, start):
    """The index of the line that ends the [FAIL result starting at `start`, or None."""
    for j in range(start, len(lines)):
        if j > start and _BOUNDARY.match(lines[j]):
            return None
        if _RESULT_TAIL.search(lines[j]):
            return j
    return None
