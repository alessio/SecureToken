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
HEADING_INTRO = "D1.5 (#69) broadcasts"
SENT = ["--rpc-url", "--non-interactive", "--broadcast", "--slow", "--account", "--sender"]
CHECKS = ["--rpc-url", "--non-interactive"]
FORBIDDEN = ["--json", "--format-json", "--debug", "--dump", "--decode-internal", "--sig", "--password ",
             "--private-key", "--etherscan-api-key"]
ALLOWED_JSON_LINE = 'cast receipt <hash> --json --rpc-url "$SEPOLIA_RPC_URL" > receipt-<n>.json'
ALLOWED_MNEMONIC_LINE = 'f=$(mktemp) && printf \'%s\\n\' "$WALKTHROUGH_MNEMONIC" > "$f" && cast wallet address --mnemonic "$f"; rm -f "$f"'


def is_allowed_json_line(line):
    return line.strip() == ALLOWED_JSON_LINE


def is_allowed_mnemonic_line(line):
    return line.strip() == ALLOWED_MNEMONIC_LINE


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
        never = set(body[3])  # step 3 is the "Never do this" list itself, which names every forbidden option
        scanned = [line for line in section() if line not in never]
        self.assertIn(HEADING_INTRO, "\n".join(scanned))  # the intro paragraph before step 1 is scanned too
        for line in scanned:
            with self.subTest(line=line):
                for bad in FORBIDDEN:
                    if bad == "--json" and is_allowed_json_line(line):
                        continue  # only the exact `cast receipt <hash> --json` line is allowed
                    self.assertNotIn(bad, line)
                if "--mnemonic " in line:
                    self.assertEqual(line.count("--mnemonic "), 1, line)
                    self.assertTrue(is_allowed_mnemonic_line(line), line)
                self.assertNotRegex(line, r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
                self.assertNotRegex(line, r"://[^/\s]*@")
        self.assertIn("--json", "\n".join(body[3]))

    def test_5b_json_exception_is_only_a_lone_cast_receipt_line(self):
        # Tests the shared predicate used by test_5b_no_forbidden_option_outside_the_never_list.
        self.assertTrue(is_allowed_json_line(f"     {ALLOWED_JSON_LINE}"))
        for line in (
            f"{ALLOWED_JSON_LINE} & whoami",
            f"{ALLOWED_JSON_LINE} $(id)",
            f"{ALLOWED_JSON_LINE} `id`",
            'cast receipt <hash> --json; forge script x --json',
            'cast receipt <hash> --json && forge script x',
            'cast receipt <hash> --json | forge script x',
            'run `cast receipt <hash> --json`',
            'cast receipt <hash> --json --rpc-url "$SEPOLIA_RPC_URL" > receipt-1.json',
        ):
            self.assertFalse(is_allowed_json_line(line), line)
        self.assertTrue(is_allowed_mnemonic_line(f"     {ALLOWED_MNEMONIC_LINE}"))
        self.assertFalse(is_allowed_mnemonic_line(f"echo secret; {ALLOWED_MNEMONIC_LINE}"))

    def test_5c_no_unlocked_beside_the_rpc_url(self):
        for line in section():
            if "$SEPOLIA_RPC_URL" in line:
                self.assertNotIn("--unlocked", line)

    def test_5e_public_forge_commands_match_the_dry_run_flags(self):
        commands = forge_commands()
        self.assertEqual([(n, flags(c)[0]) for n, c in commands],
                         [(6, "script/Deploy.s.sol:Deploy"), (8, "script/Walkthrough.s.sol:Walkthrough"),
                          (9, "script/Checks.s.sol:Checks"), (11, "script/Checks.s.sol:Checks")])
        for (n, command), expected in zip(commands, (SENT, SENT, CHECKS, CHECKS)):
            with self.subTest(step=n):
                self.assertEqual(flags(command)[1], expected)
                self.assertIn('--rpc-url "$SEPOLIA_RPC_URL"', command)
        # Each Checks run has its own log: step 11 must not truncate step 9's `early-execute` evidence.
        self.assertTrue(commands[2][1].endswith("| tee checks-waiting.log"), commands[2][1])
        self.assertTrue(commands[3][1].endswith("| tee checks-complete.log"), commands[3][1])
        self.assertNotIn("checks-waiting.log", commands[3][1])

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
        eleven = "\n".join(body[11])
        self.assertLess(eleven.index("forge script"), eleven.index("rm -rf cache/"))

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


class TestRunbookReview(unittest.TestCase):
    """The PR #93 review round: quoting, the loaded mnemonic, the fork rehearsal, the scan and the export folder."""

    def test_values_with_spaces_are_single_quoted(self):
        two = "\n".join(steps()[2])
        self.assertIn("single quotes", two)
        self.assertIn("WALKTHROUGH_MNEMONIC='", two)
        self.assertIn("TOKEN_NAME='", two)
        header = "\n".join(ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()[:6])
        self.assertIn("read by the shell", header)
        self.assertIn("single quotes", header)

    def test_mnemonic_check_reads_the_loaded_value_after_the_load(self):
        two = "\n".join(steps()[2])
        load = two.index("set -a; . ./.env; set +a")
        check = two.index("printf '%s\\n' \"$WALKTHROUGH_MNEMONIC\" > \"$f\"")
        self.assertLess(load, check)
        self.assertIn('cast wallet address --mnemonic "$f"', two)
        self.assertIn('rm -f "$f"', two)
        self.assertLess(check, two.index("(foundry|dapp)_"))
        self.assertIn("No later step `tee`s output to a file until this check passes", two)

    def test_forge_config_checks_are_in_step_two(self):
        two = "\n".join(steps()[2])
        self.assertIn("env | cut -d= -f1 | grep -i -E '^(foundry|dapp)_'", two)
        self.assertIn("cut -d= -f1 ../.env | grep -i -E", two)

    def test_step_four_exports_to_a_fresh_folder(self):
        four = "\n".join(steps()[4])
        self.assertIn("out=$(mktemp -d)", four)
        self.assertIn('--out "$out"', four)
        self.assertIn('diff -r "$out" ../releases/v0.1.0-testnet/artefacts', four)
        self.assertNotIn("/tmp/v010", "\n".join(section()))

    def test_step_four_installs_the_packages_before_it_builds(self):
        """#117: the owner's `forge build` failed on a checkout without `node_modules`."""
        four = "\n".join(steps()[4])
        # no install scripts: this shell holds `.env`. No audit: its `npm audit fix` advice rewrites the lockfile.
        install = "(cd .. && npm ci --ignore-scripts --no-audit)"
        self.assertIn(install, four)
        self.assertLess(four.index(install), four.index("forge build\n"))

    def test_step_four_keeps_logs_out_of_the_checkout(self):
        """#117: an untracked log makes `git status --porcelain` non-empty, but step 12 reads the check logs in place."""
        four, twelve = "\n".join(steps()[4]), "\n".join(steps()[12])
        self.assertIn("outside the repository", four)
        self.assertIn("The logs of steps 9 and 11 stay in `contracts/`", four)
        self.assertIn("--log contracts/checks-waiting.log --log contracts/checks-complete.log", twelve)

    def test_rehearsal_is_consistent(self):
        five = "\n".join(steps()[5])
        self.assertIn("the `forge script` commands of steps 6, 8 and 9", five)
        self.assertNotIn("run steps 6, 8 and 9 exactly", five)
        for name in ("checks-waiting.log", "checks-waiting-cast.txt"):
            self.assertIn(name, five)

    def test_step_twelve_scan_covers_evidence_files_only(self):
        twelve = "\n".join(steps()[12])
        self.assertIn("run files, the receipt files and the logs", twelve)
        self.assertIn("not the record", twelve)
        self.assertIn("where `.env` is loaded", twelve)
        self.assertIn("git rev-parse 'v0.1.0-testnet^{commit}'", twelve)
        self.assertNotIn("--commit \"$(git rev-parse HEAD", twelve)
        self.assertIn('<(printf', twelve)

    def test_step_three_lists_every_forbidden_option(self):
        three = "\n".join(steps()[3])
        for option in ("--json", "--format-json", "--debug", "--dump", "--decode-internal", "--sig", "--private-key",
                       "--etherscan-api-key", "--password"):
            self.assertIn(option, three)

    def test_step_twelve_uses_the_tool_from_main(self):
        """#112: the tagged checkout holds the deploy tool from before #90, #104 and #110."""
        twelve = "\n".join(steps()[12])
        switch = "git checkout main && git pull --ff-only"
        self.assertIn(switch, twelve)
        self.assertLess(twelve.index(switch), twelve.index("deploy_tool.py"))

    def test_release_notes_check_block_does_not_leave_the_shell_in_artefacts(self):
        text = (ROOT / "releases" / "v0.1.0-testnet" / "RELEASE.md").read_text(encoding="utf-8")
        self.assertIn("(cd releases/v0.1.0-testnet/artefacts && sha256sum --check --strict SHA256SUMS)", text)
        self.assertEqual([line for line in text.splitlines() if line.startswith("cd ")], [])

    def test_intro_owner_only_and_command_count(self):
        intro = "\n".join(line for line in section() if not re.match(r"^\d+\. \*\*", line))
        # Take only lines before step 1.
        all_lines = section()
        before_step_1 = "\n".join(all_lines[:next(i for i, l in enumerate(all_lines) if l.startswith("1. **"))])
        self.assertIn("Every step below is the owner's: a thread never runs one", before_step_1)
        self.assertIn("four `forge script` commands", before_step_1)
        self.assertNotIn("three `forge script` commands", before_step_1)
        self.assertIn(intro.splitlines()[0], before_step_1)

    def test_step_two_single_quotes_every_env_value(self):
        two = "\n".join(steps()[2])
        self.assertIn("put every value in single quotes", two)

    def test_step_eight_execute_after_command_lists_receipt(self):
        cmd_lines = [l for l in steps()[8] if "deploy_tool.py walkthrough execute-after" in l]
        self.assertEqual(len(cmd_lines), 1)
        self.assertIn("--receipt", cmd_lines[0])

    def test_step_nine_mnemonic_gate(self):
        nine = "\n".join(steps()[9])
        self.assertIn("and only after step 2's mnemonic check passed", nine)

    def test_step_twelve_scan_names_cast_files(self):
        twelve = "\n".join(steps()[12])
        self.assertIn("*-cast.txt", twelve)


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

    def test_mnemonic_is_marked_secret(self):
        i = self.lines.index("WALKTHROUGH_MNEMONIC=")
        comment = " ".join(line for line in self.lines[max(0, i - 3):i] if line.startswith("#"))
        self.assertIn("Secret", comment)
        self.assertIn("single quotes", comment)

    def test_holder_and_account_comments(self):
        text = "\n".join(self.lines)
        self.assertIn('cast wallet address --account "$DEPLOYER_ACCOUNT"', text)
        self.assertIn("keystore name", text)


if __name__ == "__main__":
    unittest.main()
