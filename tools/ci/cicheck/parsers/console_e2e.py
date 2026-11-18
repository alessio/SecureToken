"""apps/console/scripts/e2e.mjs (`npm run e2e`).

Counts the lines that start `PASS ` or `FAIL `, and reads the verdict line, `E2E PASSED`,
`E2E FAILED` or `E2E ERROR <error>`. The script prints the free-text check name and the error on
one line, so a failing id is the rest of the FAIL line, trimmed.

Unparsed unless there is exactly one verdict line.
"""
import re

from ._common import COUNT, EXIT, FAILING, Result, ids, one_of, unparsed

SCHEMA = {"exit": EXIT, "pass_lines": COUNT, "fail_lines": COUNT,
          "verdict": one_of("PASSED", "FAILED", "ERROR"), "failing": FAILING}

_VERDICT = re.compile(r"^E2E (PASSED|FAILED|ERROR)\b")


def parse(lines, exit_code):
    verdicts = [m.group(1) for m in (_VERDICT.match(line) for line in lines) if m]
    if len(verdicts) != 1:
        return unparsed(exit_code)
    passes = [line for line in lines if line.startswith("PASS ")]
    fails = [line[len("FAIL "):].strip() for line in lines if line.startswith("FAIL ")]
    return Result({"exit": exit_code, "pass_lines": len(passes), "fail_lines": len(fails),
                   "verdict": verdicts[0], "failing": ids(fails)})
