"""Spec #66 test 13: the tool reads no environment, .env, cache, keystore, key or URL."""
import re
import subprocess
import sys
import unittest

from tests.helpers import SCRIPT, TOOL_DIR

FORBIDDEN = ["os.environ", "getenv", "environ", ".env", "cache/", "keystore", "putenv"]
OPTION = re.compile(r"--[a-z][a-z0-9-]*")
BAD_OPTIONS = {"--key", "--private-key", "--url", "--rpc", "--rpc-url", "--mnemonic", "--keystore", "--password",
               "--account", "--api-key", "--etherscan-api-key", "--api-token", "--access-token", "--auth-token", "--secret",
               "--env", "--env-file"}
# `walkthrough execute-after --token` is the token CONTRACT address (spec #83), so the bare option is allowed there
# and nowhere else; its value is checked as an address before anything else (test_receipts.py).
COMMANDS = [[], ["record"], ["record", "build"], ["record", "walkthrough"], ["record", "checks"], ["check"], ["artefacts"], ["artefacts", "export"],
            ["artefacts", "verify"], ["sums"], ["sums", "write"], ["sums", "check"], ["walkthrough"], ["walkthrough", "execute-after"]]


class TestSecrets(unittest.TestCase):
    def test_no_module_touches_the_environment_or_secret_paths(self):
        files = sorted((TOOL_DIR / "deploytool").glob("*.py")) + [SCRIPT]
        self.assertGreaterEqual(len(files), 9)
        for f in files:
            text = f.read_text(encoding="utf-8")
            for word in FORBIDDEN:
                self.assertNotIn(word, text, f"{f.name} mentions {word!r}")

    def test_no_option_takes_a_key_or_url(self):
        seen = set()
        for cmd in COMMANDS:
            r = subprocess.run([sys.executable, str(SCRIPT), *cmd, "--help"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, (cmd, r.stderr))
            seen |= set(OPTION.findall(r.stdout))
        self.assertTrue({"--broadcast", "--artifact", "--network"} <= seen, seen)
        self.assertEqual(seen & BAD_OPTIONS, set())
        self.assertTrue({"--receipt", "--chain-id"} <= seen, seen)

    def test_the_token_option_exists_only_on_execute_after_and_names_a_contract_address(self):
        for cmd in COMMANDS:
            r = subprocess.run([sys.executable, str(SCRIPT), *cmd, "--help"], capture_output=True, text=True)
            has = "--token" in OPTION.findall(r.stdout)
            self.assertEqual(has, cmd == ["walkthrough", "execute-after"], cmd)
            if has:
                self.assertIn("contract address", " ".join(r.stdout.split()))

    def test_the_tool_does_not_import_networking(self):
        for f in sorted((TOOL_DIR / "deploytool").glob("*.py")):
            text = f.read_text(encoding="utf-8")
            for mod in ("socket", "urllib", "http.client", "requests", "ssl"):
                self.assertNotRegex(text, rf"^\s*(import|from)\s+{re.escape(mod)}\b", f"{f.name} imports {mod}")


if __name__ == "__main__":
    unittest.main()
