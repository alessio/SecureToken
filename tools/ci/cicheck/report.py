"""What run_suite.py prints for a verdict (spec #22): the BASELINE line, an annotation, a summary line.

- `verdict_line`: `BASELINE <job>: <VERDICT> | expected <json> | observed <json> | info <json>`.
  The JSON is the registry's form, so `observed` can be copied into a gap as it is.
- `annotation`: a GitHub workflow command. `::error title=Baseline missed (<job>)::...` for
  MISSED, GAP_CHANGED and GAP_FIXED; `::warning title=Known gap #<n> (<job>)::...` for KNOWN_GAP,
  listing the gap's failing ids or saying `coarse`. None for MEETS.
- `summary_line`: one Markdown line for `$GITHUB_STEP_SUMMARY`, with the job id and the verdict.
"""
import json

from cicheck.registry import Registry, is_coarse
from cicheck.verdict import Verdict

README = "tools/ci/README.md"


def to_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def verdict_line(job: str, verdict: Verdict, expected: dict, observed: dict, info: dict) -> str:
    return (f"BASELINE {job}: {verdict.value} | expected {to_json(expected)} | "
            f"observed {to_json(observed)} | info {to_json(info)}")


def annotation(job: str, verdict: Verdict, registry: Registry, observed: dict):
    """The workflow command for `verdict`, or None for MEETS."""
    entry = registry.jobs[job]
    gap = registry.known_gaps.get(job)
    claim = f"{entry.stated} ({entry.source})"
    if verdict is Verdict.MEETS:
        return None
    if verdict is Verdict.KNOWN_GAP:
        return _command("warning", f"Known gap #{gap.issue} ({job})",
                        f"KNOWN_GAP: {job} misses its stated baseline, {claim}, and matches its "
                        f"registered known gap, tied to #{gap.issue}. {_precision(gap.observed)}")
    title = f"Baseline missed ({job})"
    if verdict is Verdict.MISSED:
        message = (f"MISSED: {job} does not meet its stated baseline, {claim}. Expected "
                   f"{to_json(entry.expect)}, observed {to_json(observed)}. A failure this PR "
                   f"causes is a regression to fix, never a gap; for a failure that already "
                   f"exists, see {README}.")
    elif verdict is Verdict.GAP_FIXED:
        message = (f"GAP_FIXED: {job} meets its stated baseline again: remove the gap, and close "
                   f"or update #{gap.issue} ({README}).")
    else:
        message = (f"GAP_CHANGED: {job} no longer matches its known gap (#{gap.issue}). "
                   f"Registered {to_json(gap.observed)}, observed {to_json(observed)}. Any "
                   f"change to a gapped result fails: investigate it as a possible regression "
                   f"({README}).")
    return _command("error", title, message)


def summary_line(job: str, verdict: Verdict, registry: Registry) -> str:
    gap = registry.known_gaps.get(job)
    detail = {
        Verdict.MEETS: "meets its stated baseline",
        Verdict.MISSED: "does not meet its stated baseline",
    }.get(verdict)
    if detail is None:
        precision = "coarse" if is_coarse(gap.observed) else (
            f"precise, {len(gap.observed['failing'])} failing")
        detail = {
            Verdict.KNOWN_GAP: f"known gap #{gap.issue} ({precision})",
            Verdict.GAP_FIXED: f"meets its baseline again: remove known gap #{gap.issue}",
            Verdict.GAP_CHANGED: f"no longer matches known gap #{gap.issue}",
        }[verdict]
    return f"- `{job}`: **{verdict.value}**, {detail}"


def _precision(observed: dict) -> str:
    if is_coarse(observed):
        return ("This is a coarse gap: it cannot tell one failure from another with the same "
                "exit code and counts.")
    return "Failing: " + "; ".join(observed["failing"]) + "."


def _command(kind: str, title: str, message: str) -> str:
    return f"::{kind} title={_escape_property(title)}::{_escape_data(message)}"


def _escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(text: str) -> str:
    return _escape_data(text).replace(":", "%3A").replace(",", "%2C")
