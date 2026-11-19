"""The known-gap audit (spec #22; policy rule 3): every gap's issue must be an open `type:bug`.

`gap_problems(registry, fetch_issue)` returns one problem for each gap whose issue does not exist,
is a pull request, is not open, or lacks the `type:bug` label. `fetch_issue(number)` returns the
issue as the REST API gives it (`GET /repos/{owner}/{repo}/issues/{number}`), `None` for a 404,
and raises AuditError for any other failure. Each issue number is fetched once, and a registry
without gaps fetches nothing.
"""
from cicheck.registry import Registry

BUG_LABEL = "type:bug"


class AuditError(Exception):
    """The issues could not be read (any failure other than a 404), or came back malformed."""


def gap_problems(registry: Registry, fetch_issue) -> list:
    issues = {}
    problems = []
    for job, gap in sorted(registry.known_gaps.items()):
        if gap.issue not in issues:
            issues[gap.issue] = fetch_issue(gap.issue)
        reasons = _reasons(issues[gap.issue], gap.issue)
        if reasons:
            problems.append(f"known gap on `{job}` names #{gap.issue}, which {' and '.join(reasons)}"
                            f": a gap needs an open `{BUG_LABEL}` issue (tools/ci/README.md)")
    return problems


def _reasons(issue, number) -> list:
    if issue is None:
        return ["does not exist"]
    if not isinstance(issue, dict):
        raise AuditError(f"issue #{number}: expected a JSON object, got {type(issue).__name__}")
    labels = issue.get("labels", [])
    if not isinstance(labels, list):
        raise AuditError(f"issue #{number}: `labels` is not a list")
    names = {label.get("name") if isinstance(label, dict) else label for label in labels}
    reasons = []
    if issue.get("pull_request") is not None:
        reasons.append("is a pull request")
    if issue.get("state") != "open":
        reasons.append(f"is {issue.get('state') or 'not open'}")
    if BUG_LABEL not in names:
        reasons.append(f"lacks the `{BUG_LABEL}` label")
    return reasons
