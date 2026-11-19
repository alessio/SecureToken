"""The known-gap audit (spec #22, `cicheck.audit`; policy rule 3), with a fake `fetch_issue`.

`gap_problems(registry, fetch_issue)` returns one problem for each gap whose issue is missing
(`None`, a 404), is a pull request, is not open, or lacks the `type:bug` label. Each issue number
is fetched once, and an empty `known_gaps` fetches nothing. An AuditError propagates.
"""
import json
import unittest

from cicheck.audit import AuditError, gap_problems
from cicheck.registry import loads


def registry(gaps):
    jobs = {}
    for job in ["e2e-js", "console", "ports-swift"]:
        jobs[job] = {"parser": "exit-only", "expect": {"exit": 0}, "stated": "passes",
                     "source": "README.md"}
    known = {job: {"issue": issue, "observed": {"exit": 1}, "reason": "r"}
             for job, issue in gaps.items()}
    return loads(json.dumps({"version": 1, "jobs": jobs, "known_gaps": known}))


def issue(state="open", labels=("type:bug", "role:implementer"), pull_request=False):
    data = {"number": 7, "state": state, "labels": [{"name": n} for n in labels]}
    if pull_request:
        data["pull_request"] = {"url": "https://api.github.com/repos/o/r/pulls/7"}
    return data


class FakeFetch:
    def __init__(self, issues):
        self.issues = issues
        self.calls = []

    def __call__(self, number):
        self.calls.append(number)
        result = self.issues[number]
        if isinstance(result, Exception):
            raise result
        return result


class GapProblemsTest(unittest.TestCase):
    def test_an_open_type_bug_passes(self):
        fetch = FakeFetch({31: issue()})
        self.assertEqual(gap_problems(registry({"e2e-js": 31}), fetch), [])
        self.assertEqual(fetch.calls, [31])

    def test_each_bad_issue_gives_one_problem_that_names_the_job_and_the_issue(self):
        cases = {"missing": None,
                 "pull request": issue(pull_request=True),
                 "closed": issue(state="closed"),
                 "no type:bug label": issue(labels=("type:spec",))}
        for label, result in cases.items():
            with self.subTest(case=label):
                problems = gap_problems(registry({"console": 44}), FakeFetch({44: result}))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("console", problems[0])
                self.assertIn("#44", problems[0])

    def test_a_problem_says_what_is_wrong(self):
        words = {"does not exist": None, "pull request": issue(pull_request=True),
                 "closed": issue(state="closed"), "type:bug": issue(labels=())}
        for word, result in words.items():
            with self.subTest(word=word):
                [problem] = gap_problems(registry({"console": 44}), FakeFetch({44: result}))
                self.assertIn(word, problem)

    def test_any_state_but_open_is_a_problem(self):
        for state in [None, "locked", "OPEN"]:
            with self.subTest(state=state):
                data = issue()
                if state is None:
                    del data["state"]
                else:
                    data["state"] = state
                problems = gap_problems(registry({"console": 44}), FakeFetch({44: data}))
                self.assertEqual(len(problems), 1, problems)

    def test_labels_may_be_plain_strings(self):
        data = issue()
        data["labels"] = ["type:bug"]
        self.assertEqual(gap_problems(registry({"console": 44}), FakeFetch({44: data})), [])

    def test_two_gaps_that_share_an_issue_fetch_it_once(self):
        fetch = FakeFetch({31: issue(state="closed")})
        problems = gap_problems(registry({"e2e-js": 31, "console": 31}), fetch)
        self.assertEqual(fetch.calls, [31])
        self.assertEqual(len(problems), 2)

    def test_several_issues(self):
        fetch = FakeFetch({31: issue(), 28: issue(state="closed")})
        problems = gap_problems(registry({"e2e-js": 31, "ports-swift": 28}), fetch)
        self.assertEqual(sorted(fetch.calls), [28, 31])
        self.assertEqual(len(problems), 1)
        self.assertIn("ports-swift", problems[0])

    def test_no_gaps_makes_no_call(self):
        fetch = FakeFetch({})
        self.assertEqual(gap_problems(registry({}), fetch), [])
        self.assertEqual(fetch.calls, [])

    def test_an_audit_error_propagates(self):
        fetch = FakeFetch({31: AuditError("HTTP 500")})
        with self.assertRaises(AuditError):
            gap_problems(registry({"e2e-js": 31}), fetch)

    def test_a_malformed_issue_is_an_audit_error(self):
        for result in ["open", ["open"], {"state": "open", "labels": "type:bug"}]:
            with self.subTest(result=result), self.assertRaises(AuditError):
                gap_problems(registry({"e2e-js": 31}), FakeFetch({31: result}))


if __name__ == "__main__":
    unittest.main()
