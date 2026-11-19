"""packages/e2e-js/test_v5.js.

Reads the last `Result: P passed, F failed` line, and every `  FAIL <name> <detail>` line that its
`check()` prints. The harness prints the free-text name and the detail on one line, so the id is
the rest of the line, trimmed; the detail is the same for the same failure. A harness error,
`(harness error) <message>`, is cut after `(harness error)`, because the message can vary.

Unparsed when there is no `Result:` line (for example after `HARNESS ERROR`), or when F is not
the number of FAIL lines.
"""
import re

from ._common import COUNT, EXIT, FAILING, Result, ids, last, unparsed

SCHEMA = {"exit": EXIT, "passed": COUNT, "failed": COUNT, "failing": FAILING}

_RESULT = re.compile(r"^Result: (\d+) passed, (\d+) failed\s*$")
_FAIL = re.compile(r"^\s*FAIL (.*)$")
_HARNESS_ERROR = "(harness error)"


def fail_id(rest: str) -> str:
    """The id of a FAIL line from the text after `FAIL `."""
    cut = rest.find(" " + _HARNESS_ERROR)
    if cut >= 0:
        rest = rest[:cut + 1 + len(_HARNESS_ERROR)]
    return rest.strip()


def parse(lines, exit_code):
    summary = last(_RESULT.match(line) for line in lines)
    fails = [m.group(1) for m in (_FAIL.match(line) for line in lines) if m]
    if summary is None:
        return unparsed(exit_code)
    passed, failed = (int(g) for g in summary.groups())
    if failed != len(fails):
        return unparsed(exit_code)
    return Result({"exit": exit_code, "passed": passed, "failed": failed,
                   "failing": ids(fail_id(rest) for rest in fails)})
