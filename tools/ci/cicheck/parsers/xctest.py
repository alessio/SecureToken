"""`swift test` (XCTest).

Reads the last `Executed N tests, with F failures (U unexpected)` line, which is the "All tests"
suite's (each suite prints its own first), and every `Test Case '<name>' failed` line. `failing`
holds the quoted name: `-[Module.Class testMethod]` on macOS, `Class.testMethod` on Linux. F counts
failed assertions, not tests, so it is not checked against `failing`.

Unparsed when there is no `Executed` line (for example a build failure), or when the last one is
in another form, such as `with 1 test skipped and 0 failures`: `compared` has no skip count, so a
skipped test must not look like a pass.
"""
import re

from ._common import COUNT, EXIT, FAILING, Result, ids, unparsed

SCHEMA = {"exit": EXIT, "executed": COUNT, "failures": COUNT, "unexpected": COUNT,
          "failing": FAILING}

_ANY_EXECUTED = re.compile(r"^\s*Executed \d+ tests?, with ")
_EXECUTED = re.compile(r"^\s*Executed (\d+) tests?, with (\d+) failures? \((\d+) unexpected\)")
_FAILED = re.compile(r"^Test Case '(.+)' failed \(")


def parse(lines, exit_code):
    executed = [line for line in lines if _ANY_EXECUTED.match(line)]
    failing = [m.group(1) for m in (_FAILED.match(line) for line in lines) if m]
    summary = _EXECUTED.match(executed[-1]) if executed else None
    if summary is None:
        return unparsed(exit_code)
    count, failures, unexpected = (int(g) for g in summary.groups())
    return Result({"exit": exit_code, "executed": count, "failures": failures,
                   "unexpected": unexpected, "failing": ids(failing)})
