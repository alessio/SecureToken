"""The audit_gaps.py command line (spec #22; policy rule 3), against a local http.server stub.

    audit_gaps.py [--registry PATH] [--api-url URL]

It reads GITHUB_REPOSITORY and GITHUB_TOKEN. With no gaps it sends no request and exits 0.
Exit codes: 0 when every gap's issue is an open `type:bug`; 1 when it prints problems, one per
line; 2 for an unusable registry, a missing variable while gaps exist, or an API failure other
than a 404. It never prints the token.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cicheck.github_api import issue_fetcher

SCRIPT = Path(__file__).resolve().parents[1] / "audit_gaps.py"
PY = sys.executable
TOKEN = "ghs_auditTestToken0123456789"
REPO = "alessio/SecureToken"

ISSUES = {
    31: {"number": 31, "state": "open", "labels": [{"name": "type:bug"}]},
    32: {"number": 32, "state": "closed", "labels": [{"name": "type:bug"}]},
}


class Stub(BaseHTTPRequestHandler):
    """GET /repos/<REPO>/issues/<n>: ISSUES[n], 404 for an unknown n, 500 for n = 500, for
    n = 302 a redirect to issue 31, for n = 601 a malformed status line, and for n = 602 a body
    cut short."""

    requests = []

    def do_GET(self):  # noqa: N802 (http.server's naming)
        Stub.requests.append((self.path, self.headers.get("Authorization")))
        prefix = f"/repos/{REPO}/issues/"
        number = int(self.path[len(prefix):]) if self.path.startswith(prefix) else -1
        if number == 500:
            self._send(500, {"message": "Server Error"})
        elif number == 601:
            self.wfile.write(b"HTTP/1.1 abc\r\n\r\n")
            self.close_connection = True
        elif number == 602:
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b'{"state"')
            self.close_connection = True
        elif number == 302:
            self.send_response(302)
            self.send_header("Location", f"{prefix}31")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif number in ISSUES:
            self._send(200, ISSUES[number])
        else:
            self._send(404, {"message": "Not Found"})

    def _send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Proxy(BaseHTTPRequestHandler):
    """A forward proxy that records what it is sent, and forwards nothing."""

    requests = []

    def do_GET(self):  # noqa: N802 (http.server's naming)
        Proxy.requests.append((self.path, self.headers.get("Authorization")))
        self.send_response(502)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AuditGapsCliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.api = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.proxy = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()
        cls.proxy_url = f"http://127.0.0.1:{cls.proxy.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        for server in (cls.server, cls.proxy):
            server.shutdown()
            server.server_close()

    def setUp(self):
        Stub.requests = []
        Proxy.requests = []
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)

    def registry(self, gaps):
        jobs = {job: {"parser": "exit-only", "expect": {"exit": 0}, "stated": "passes",
                      "source": "README.md"} for job in ["e2e-js", "console"]}
        known = {job: {"issue": n, "observed": {"exit": 1}, "reason": "r"}
                 for job, n in gaps.items()}
        path = Path(self._dir.name) / "baselines.json"
        path.write_text(json.dumps({"version": 1, "jobs": jobs, "known_gaps": known}),
                        encoding="utf-8")
        return str(path)

    def run_cli(self, registry, token=TOKEN, repo=REPO, api=None, extra_env=None):
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_TOKEN", "GITHUB_REPOSITORY")
               and k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")}
        env.update(extra_env or {})
        if token is not None:
            env["GITHUB_TOKEN"] = token
        if repo is not None:
            env["GITHUB_REPOSITORY"] = repo
        proc = subprocess.run([PY, str(SCRIPT), "--registry", registry, "--api-url",
                               api or self.api], capture_output=True, text=True, env=env,
                              timeout=60)
        self.assertNotIn(TOKEN, proc.stdout)
        self.assertNotIn(TOKEN, proc.stderr)
        return proc

    def test_no_gaps_and_no_token_exits_0_without_a_request(self):
        proc = self.run_cli(self.registry({}), token=None, repo=None)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(Stub.requests, [])

    def test_a_gap_and_no_token_exits_2(self):
        proc = self.run_cli(self.registry({"e2e-js": 31}), token=None)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("GITHUB_TOKEN", proc.stderr)
        self.assertEqual(Stub.requests, [])

    def test_a_gap_and_no_repository_exits_2(self):
        proc = self.run_cli(self.registry({"e2e-js": 31}), repo=None)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("GITHUB_REPOSITORY", proc.stderr)

    def test_an_open_bug_exits_0_and_sends_the_token(self):
        proc = self.run_cli(self.registry({"e2e-js": 31}))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(Stub.requests, [(f"/repos/{REPO}/issues/31", f"Bearer {TOKEN}")])

    def test_a_closed_issue_exits_1_and_prints_the_problem(self):
        proc = self.run_cli(self.registry({"e2e-js": 31, "console": 32}))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        problems = [line for line in proc.stdout.splitlines() if "#32" in line]
        self.assertEqual(len(problems), 1, proc.stdout)
        self.assertIn("console", problems[0])
        self.assertIn("closed", problems[0])

    def test_a_missing_issue_exits_1(self):
        proc = self.run_cli(self.registry({"e2e-js": 404}))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("#404", proc.stdout)

    def test_a_500_response_exits_2(self):
        proc = self.run_cli(self.registry({"e2e-js": 500}))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("500", proc.stderr)

    def test_a_port_with_nothing_listening_exits_2(self):
        proc = self.run_cli(self.registry({"e2e-js": 31}), api=f"http://127.0.0.1:{free_port()}")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_an_unusable_registry_exits_2(self):
        path = Path(self._dir.name) / "bad.json"
        path.write_text("{", encoding="utf-8")
        self.assertEqual(self.run_cli(str(path)).returncode, 2)

    def test_the_token_is_never_sent_in_clear_text_to_a_remote_host(self):
        proc = self.run_cli(self.registry({"e2e-js": 31}), api="http://api.github.com")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(Stub.requests, [])
        # Refused before any connection, not merely failed: the message names the rule.
        self.assertIn("--api-url must be https://", proc.stderr)

    def test_a_redirect_is_not_followed(self):
        # urllib would resend the Authorization header to wherever a redirect points.
        proc = self.run_cli(self.registry({"e2e-js": 302}))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("302", proc.stderr)
        self.assertEqual(Stub.requests, [(f"/repos/{REPO}/issues/302", f"Bearer {TOKEN}")])

    def test_this_machine_is_never_reached_through_a_proxy(self):
        # Plain HTTP is allowed only to this machine. A proxy would receive the token in clear.
        proxy = {"http_proxy": self.proxy_url, "HTTP_PROXY": self.proxy_url}
        proc = self.run_cli(self.registry({"e2e-js": 31}), extra_env=proxy)
        self.assertEqual(Proxy.requests, [])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(Stub.requests, [(f"/repos/{REPO}/issues/31", f"Bearer {TOKEN}")])

    def test_a_malformed_response_exits_2(self):
        for number in (601, 602):
            with self.subTest(number=number):
                proc = self.run_cli(self.registry({"e2e-js": number}))
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertIn(f"issues/{number}", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

    def test_a_token_that_is_not_one_line_of_visible_ascii_exits_2_and_is_never_printed(self):
        for token in [TOKEN + "\n", f"{TOKEN}\r\nX-Injected: 1", f"{TOKEN} trailing", "\tghs_t"]:
            with self.subTest(token=token):
                proc = self.run_cli(self.registry({"e2e-js": 31}), token=token)
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertIn("GITHUB_TOKEN", proc.stderr)
                self.assertNotIn("ghs_", proc.stdout + proc.stderr)
                self.assertEqual(Stub.requests, [])

    def test_a_malformed_repository_exits_2(self):
        for repo in ["../../etc", "alessio", f"{REPO}\n", f"{REPO}/issues", "a/.."]:
            with self.subTest(repo=repo):
                proc = self.run_cli(self.registry({"e2e-js": 31}), repo=repo)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(Stub.requests, [])


class IssueFetcherTest(unittest.TestCase):
    """`issue_fetcher` checks its own inputs, whoever calls it."""

    def test_a_malformed_token_is_refused_without_quoting_it(self):
        for token in ["ghs_secret\n", "ghs_secret value", "", None]:
            with self.subTest(token=token), self.assertRaises(ValueError) as ctx:
                issue_fetcher("https://api.github.com", REPO, token)
            self.assertNotIn("ghs_secret", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
