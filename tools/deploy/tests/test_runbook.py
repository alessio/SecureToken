"""Spec #68 test 5: static checks of the owner's Sepolia runbook and deploy.env.example."""
import re
import shlex
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
README = ROOT / "contracts" / "script" / "README.md"
ENV_EXAMPLE = ROOT / "deploy.env.example"
SIGNER_TEST = ROOT / "tools" / "script-dry-run" / "test" / "signer.dryrun.test.cjs"
HEADING = "## Sepolia: the owner's steps"
CHAIN = "11155111"

# D1.3d's argument list, `ARGV` in tools/script-dry-run/test/signer.dryrun.test.cjs (test 1), minus
# `--password-file` and its value (CI only: here the owner types the password). A change to either side
# must change both; `test_5e_constant_matches_the_dry_run_test` fails when they drift apart.
SENT = ["--rpc-url", "--non-interactive", "--broadcast", "--slow", "--account", "--sender"]
CHECKS = ["--rpc-url", "--non-interactive"]
FORBIDDEN = ["--json", "--format-json", "--debug", "--dump", "--decode-internal", "--sig", "--password ",
             "--private-key", "--etherscan-api-key"]


def section():
    lines = README.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line == HEADING)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1:end]


def steps():
    """{number: [lines]} for the top-level numbered items of the section."""
    found, current = {}, None
    for line in section():
        m = re.match(r"^(\d+)\. \*\*", line)
        if m:
            current = int(m.group(1))
            found[current] = []
        if current is not None:
            found[current].append(line)
    return found


def forge_commands():
    out = []
    for n, lines in steps().items():
        for line in lines:
            if line.strip().startswith("forge script "):
                out.append((n, line.strip()))
    return out


def flags(command):
    tokens = shlex.split(command.split("|")[0])
    return tokens[2], [t for t in tokens[3:] if t.startswith("--")]


class TestRunbook(unittest.TestCase):
    def test_section_has_thirteen_steps_in_order(self):
        self.assertEqual(list(steps()), list(range(1, 14)))

    def test_5a_broadcasts_are_slow_and_non_interactive(self):
        found = [line for line in section() if "forge script" in line and "--broadcast" in line]
        self.assertTrue(found)
        for line in found:
            with self.subTest(line=line):
                self.assertIn("--slow", line)
                self.assertIn("--non-interactive", line)

    def test_5b_no_forbidden_option_outside_the_never_list(self):
        body = steps()
        for n, lines in body.items():
            if n == 3:  # step 3 is the "Never do this" list itself, which names every forbidden option
                continue
            for line in lines:
                with self.subTest(step=n, line=line):
                    for bad in FORBIDDEN:
                        if bad == "--json" and "cast receipt " in line:
                            continue  # `cast receipt <hash> --json` is a cast call that prints a public receipt
                        self.assertNotIn(bad, line)
                    for m in re.finditer(r"--mnemonic ", line):
                        self.assertIn("cast wallet address --mnemonic <file>", line)
                    self.assertNotRegex(line, r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
                    self.assertNotRegex(line, r"://[^/\s]*@")
        self.assertIn("--json", "\n".join(body[3]))

    def test_5c_no_unlocked_beside_the_rpc_url(self):
        for line in section():
            if "$SEPOLIA_RPC_URL" in line:
                self.assertNotIn("--unlocked", line)

    def test_5e_public_forge_commands_match_the_dry_run_flags(self):
        commands = forge_commands()
        self.assertEqual([(n, flags(c)[0]) for n, c in commands],
                         [(6, "script/Deploy.s.sol:Deploy"), (8, "script/Walkthrough.s.sol:Walkthrough"),
                          (9, "script/Checks.s.sol:Checks")])
        for (n, command), expected in zip(commands, (SENT, SENT, CHECKS)):
            with self.subTest(step=n):
                self.assertEqual(flags(command)[1], expected)
                self.assertIn('--rpc-url "$SEPOLIA_RPC_URL"', command)

    def test_5e_constant_matches_the_dry_run_test(self):
        text = SIGNER_TEST.read_text(encoding="utf-8")
        argv = re.search(r"const ARGV = .*?\];", text, re.S).group(0)
        in_ci = [t for t in re.findall(r"'(--[a-z-]+)'", argv) if t != "--password-file"]
        self.assertEqual(in_ci, SENT)

    def test_5f_tag_is_annotated(self):
        text = "\n".join(section())
        self.assertIn("git tag -a v0.1.0-testnet", text)
        self.assertNotIn("git tag -s", text)
        self.assertNotIn("-s v0.1.0-testnet", text)

    def test_5g_checks_are_repeated_right_away(self):
        for n in (9, 11):
            with self.subTest(step=n):
                text = "\n".join(steps()[n])
                self.assertRegex(text, r"cast call --from [^\n]*--block")
                self.assertRegex(text, r"immediately|as soon as")

    def test_5h_cache_is_deleted_last(self):
        body = steps()
        self.assertIn("rm -rf cache/Deploy.s.sol/11155111 cache/Walkthrough.s.sol/11155111 "
                      "cache/Checks.s.sol/11155111", "\n".join(body[11]))
        for n in (12, 13):
            self.assertNotIn("forge script", "\n".join(body[n]))

    def test_5i_wait_comes_from_the_receipts(self):
        body = steps()
        eight = "\n".join(body[8])
        self.assertIn("deploy_tool.py walkthrough execute-after", eight)
        self.assertIn(f"--chain-id {CHAIN}", eight)
        self.assertIn("--receipt", eight)
        self.assertIn("no recovery is pending", eight)
        record = [line for line in body[12] if "record walkthrough" in line]
        self.assertTrue(record)
        for line in record:
            self.assertIn("--receipt", line)
        for n, lines in body.items():
            for line in lines:
                if "resumeAt" in line or "resume after" in line:
                    with self.subTest(step=n):
                        self.assertIn("do not use it", line)


class TestEnvExample(unittest.TestCase):
    def setUp(self):
        self.lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()

    def test_5d_no_forge_config_names_and_empty_assignments(self):
        text = "\n".join(self.lines)
        self.assertNotRegex(text, r"(?i)foundry_|dapp_")
        self.assertNotRegex(text, r"(?i)password")
        for line in self.lines:
            if line and not line.startswith("#"):
                with self.subTest(line=line):
                    self.assertRegex(line, r"^[A-Z][A-Z0-9_]*=$")

    def test_5d_optional_variables_are_only_commented_out(self):
        for name in ("WALKTHROUGH_GAS_TOPUP", "WALKTHROUGH_STOP_AFTER"):
            with self.subTest(name=name):
                self.assertEqual([line for line in self.lines if name in line and not line.startswith("# ")], [])
                self.assertIn(f"# {name}=", self.lines)

    def test_two_groups_and_the_required_variables(self):
        secret = next(i for i, line in enumerate(self.lines) if line.startswith("# ") and "secret (owner's machine only)" in line)
        public = next(i for i, line in enumerate(self.lines) if line.startswith("# ") and "public deployment values" in line)
        self.assertLess(secret, public)
        assigned = {line[:-1]: i for i, line in enumerate(self.lines) if re.match(r"^[A-Z][A-Z0-9_]*=$", line)}
        self.assertEqual(sorted(assigned), sorted(
            ["SEPOLIA_RPC_URL", "ETHERSCAN_API_KEY", "DEPLOYER_ACCOUNT", "HOLDER_ADDRESS", "TOKEN_NAME", "TOKEN_SYMBOL",
             "TOKEN_SUPPLY", "RECOVERY_DELAY", "TARGET_CHAIN_ID", "TOKEN_ADDRESS", "WALKTHROUGH_MNEMONIC"]))
        for name in ("SEPOLIA_RPC_URL", "ETHERSCAN_API_KEY"):
            self.assertTrue(secret < assigned[name] < public, name)
        for name in set(assigned) - {"SEPOLIA_RPC_URL", "ETHERSCAN_API_KEY"}:
            self.assertGreater(assigned[name], public, name)
        # each variable has a comment on the line before
        for name, i in assigned.items():
            self.assertTrue(self.lines[i - 1].startswith("#"), name)

    def test_holder_and_account_comments(self):
        text = "\n".join(self.lines)
        self.assertIn('cast wallet address --account "$DEPLOYER_ACCOUNT"', text)
        self.assertIn("keystore name", text)


if __name__ == "__main__":
    unittest.main()
