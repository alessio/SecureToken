"""ci.yml's download of the Kotlin port's jars survives Maven Central's short failures (#44).

The step's own script runs here, unchanged, against a local HTTPS server that stands in for
repo1.maven.org: a `.curlrc` sends that host's connections to the server and trusts its throwaway
certificate. test_wiring.py keeps `ports-kotlin`'s copy of the step identical to `ports-deps`'.
"""
import hashlib
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import textwrap
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_port_workflows import CI, MAVEN_CENTRAL, commands, job, steps

HOST = "repo1.maven.org"
JAR = "net/example/lib/1.0/lib-1.0.jar"
BODY = b"the jar's bytes\n"
SHA1 = hashlib.sha1(BODY).hexdigest().encode()
TOOLS = ("bash", "curl", "openssl", "sha256sum", "sha1sum", "awk")


def download_script():
    """The `run: |` script of ports-deps' download step."""
    [step] = [s for s in steps(job(CI, "ports-deps")) if MAVEN_CENTRAL in s]
    return textwrap.dedent(step.split("run: |\n", 1)[1]) + "\n"


class RetryFlagsTest(unittest.TestCase):
    """What a quick run cannot show: how many retries there are, and what bounds them."""

    def setUp(self):
        [self.curl] = [c for c in commands(download_script()) if re.search(r"\bcurl\b", c)]

    def test_retries_every_error_a_bounded_number_of_times(self):
        self.assertRegex(self.curl, r"--retry 6(?!\S)")
        self.assertRegex(self.curl, r"--retry-all-errors(?!\S)")
        self.assertRegex(self.curl, r"--retry-max-time 120(?!\S)")

    def test_opens_a_new_connection_for_each_attempt(self):
        # Central limits each caller's IP. Over HTTP/2 curl keeps one connection, and so one IP, for
        # every attempt. The server below speaks only HTTP/1, so it cannot show the difference.
        self.assertRegex(self.curl, r"--http1\.1(?!\S)")

    def test_an_attempt_without_an_answer_ends(self):
        self.assertRegex(self.curl, r"--max-time 30(?!\S)")

    def test_leaves_the_wait_to_curl(self):
        # Without --retry-delay the wait doubles, and a Retry-After header is honoured.
        self.assertNotIn("--retry-delay", self.curl)


# A missing tool skips these on a developer's machine, but never in CI.
@unittest.skipUnless(os.environ.get("CI") or all(map(shutil.which, TOOLS)), f"needs {', '.join(TOOLS)}")
class DownloadStepTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.certs = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.certs.cleanup)
        cls.cert, cls.key = (os.path.join(cls.certs.name, n) for n in ("cert.pem", "key.pem"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", f"/CN={HOST}", "-addext", f"subjectAltName=DNS:{HOST}",
                        "-keyout", cls.key, "-out", cls.cert], check=True, capture_output=True)

    def run_step(self, answers):
        """Run the step. `answers` maps a path to its responses, in order: a status, a
        (status, headers) pair, or the bytes of a 200. The last one repeats."""
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.removeprefix("/maven2/")
                queue = answers[path]
                answer = queue[min(requests.count(path), len(queue) - 1)]
                requests.append(path)
                body, status, headers = b"an error page", answer, {}
                if isinstance(answer, bytes):
                    body, status = answer, 200
                elif isinstance(answer, tuple):
                    status, headers = answer
                self.send_response(status)
                for name, value in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert, self.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "ports/kotlin").mkdir(parents=True)
                (root / "ports/kotlin/maven-jars.txt").write_text(f"{'0' * 64}  {JAR}\n")
                (root / ".curlrc").write_text(
                    f'connect-to = "{HOST}:443:127.0.0.1:{server.server_port}"\n'
                    f'cacert = "{self.cert}"\nnoproxy = "*"\n')
                # GitHub runs a `run:` block with `bash -e`.
                done = subprocess.run(
                    ["bash", "-e", "-c", download_script()], cwd=root, text=True, timeout=60,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    env={"PATH": os.environ["PATH"], "CURL_HOME": tmp, "HOME": tmp, "RUNNER_TEMP": tmp})
                jar = root / "maven2" / JAR
                return done.returncode, done.stdout, requests, jar.read_bytes() if jar.exists() else None
        finally:
            server.shutdown()
            server.server_close()

    def test_retries_the_failures_seen_in_ci(self):
        # 404 and 429 on the jar, then an error on its .sha1 file: both files are retried.
        code, log, requests, jar = self.run_step({JAR: [404, 429, BODY], JAR + ".sha1": [503, SHA1]})
        self.assertEqual(code, 0, log)
        self.assertEqual(requests, [JAR] * 3 + [JAR + ".sha1"] * 2)
        self.assertEqual(jar, BODY)
        self.assertEqual(log.count("Will retry in"), 3, "the log shows each retry")
        for status in ("404", "429", "503"):
            with self.subTest(status=status):
                self.assertIn(status, log)

    def test_a_cut_off_download_starts_again_from_an_empty_file(self):
        cut_off = (200, {"Content-Length": "1000"})
        code, log, requests, jar = self.run_step({JAR: [cut_off, BODY], JAR + ".sha1": [SHA1]})
        self.assertEqual(code, 0, log)
        self.assertEqual(requests, [JAR] * 2 + [JAR + ".sha1"])
        self.assertEqual(jar, BODY)

    def test_a_lasting_failure_fails_the_step_and_names_the_url(self):
        # A Retry-After beyond the time limit makes curl give up at once.
        refused = [(429, {"Retry-After": "3600"})]
        for path, answers in ((JAR, {JAR: refused}), (JAR + ".sha1", {JAR: [BODY], JAR + ".sha1": refused})):
            with self.subTest(path=path):
                code, log, requests, _ = self.run_step(answers)
                self.assertNotEqual(code, 0)
                self.assertEqual(requests.count(path), 1)
                self.assertRegex(log, rf"(?m)^::error::.*{re.escape(MAVEN_CENTRAL + path)}(?!\S)")

    def test_a_wrong_hash_still_fails_and_is_not_retried(self):
        code, log, requests, _ = self.run_step({JAR: [b"other bytes\n"], JAR + ".sha1": [SHA1]})
        self.assertNotEqual(code, 0)
        self.assertEqual(requests, [JAR, JAR + ".sha1"])
        self.assertIn("but Maven Central's .sha1 file says", log)


if __name__ == "__main__":
    unittest.main()
