"""A read-only GitHub REST client for the audit: `issue_fetcher(api_url, repository, token)`.

The returned `fetch_issue(number)` sends `GET {api_url}/repos/{repository}/issues/{number}` with
`Authorization: Bearer <token>`. It returns the decoded issue, `None` for a 404, and raises
AuditError for anything else: another status, a redirect (which could carry the token to another
host), a network failure, or a body that is not JSON. No message ever contains the token.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from cicheck.audit import AuditError

REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
TIMEOUT_SECONDS = 30


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # the 3xx response then raises HTTPError


def check_api_url(api_url: str) -> str:
    """`api_url` without a trailing slash; ValueError unless HTTPS, or HTTP to this machine."""
    parts = urllib.parse.urlsplit(api_url)
    if parts.scheme == "https" and parts.hostname:
        return api_url.rstrip("/")
    if parts.scheme == "http" and parts.hostname in _LOOPBACK:
        return api_url.rstrip("/")
    raise ValueError(f"--api-url must be https://, or http:// to this machine, not {api_url!r}")


def check_repository(repository: str) -> str:
    if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository) \
            or ".." in repository:
        raise ValueError(f"GITHUB_REPOSITORY must be <owner>/<repo>, not {repository!r}")
    return repository


def issue_fetcher(api_url: str, repository: str, token: str, timeout: float = TIMEOUT_SECONDS):
    base = f"{check_api_url(api_url)}/repos/{check_repository(repository)}/issues/"
    opener = urllib.request.build_opener(_NoRedirect)

    def fetch_issue(number: int):
        url = f"{base}{int(number)}"
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "securetoken-audit-gaps",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        try:
            with opener.open(request, timeout=timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise AuditError(f"GET {url} returned HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise AuditError(f"GET {url} failed: {reason}") from None
        try:
            return json.loads(body)
        except ValueError:
            raise AuditError(f"GET {url} did not return JSON") from None

    return fetch_issue
