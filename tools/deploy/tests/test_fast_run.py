"""Spec #161: static checks of the fast run in contracts/script/README.md and of the rule for which run to use."""
import re
import unittest

from tests.test_runbook import CHECKS, FORBIDDEN, README, ROOT, SENT, flags

HEADING = "## Sepolia: a fast run"
RUNS = ("Fork rehearsal", "Fast run", "Release run")


def section():
    lines = README.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(HEADING))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1:end]


def commands():
    """Every line inside a ```sh block, without its indent."""
    out, inside = [], False
    for line in section():
        if line.strip().startswith("```"):
            inside = not inside
        elif inside:
            out.append(line.strip())
    return out


class TestFastRun(unittest.TestCase):
    def test_it_is_the_owners(self):
        self.assertIn("a thread never runs one", "\n".join(section()))

    def test_forge_script_commands(self):
        found = [flags(c) for c in commands() if c.startswith("forge script ")]
        self.assertEqual(found, [("script/DeployFast.s.sol:DeployFast", SENT), ("script/Walkthrough.s.sol:Walkthrough", SENT),
                                 ("script/Checks.s.sol:Checks", CHECKS)])
        for c in commands():
            if c.startswith("forge script "):
                self.assertIn('--rpc-url "$SEPOLIA_RPC_URL"', c)

    def test_no_release_script_record_or_export(self):
        text = "\n".join(commands())
        for bad in ("Deploy.s.sol:Deploy", "deploy_tool.py record", "artefacts export", "deployments/", "git tag"):
            with self.subTest(bad=bad):
                self.assertNotIn(bad, text)

    def test_no_forbidden_option(self):
        for line in section():
            with self.subTest(line=line):
                for bad in (*FORBIDDEN, "--mnemonic", "--unlocked"):
                    self.assertNotIn(bad, line)
                self.assertNotRegex(line, r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
                self.assertNotRegex(line, r"://[^/\s]*@")

    def test_its_own_checkout_and_phrase(self):
        text = "\n".join(section())
        self.assertEqual(commands()[:2], ["git clone https://github.com/alessio/SecureToken.git SecureToken-fast",
                                          "cd SecureToken-fast/contracts"])
        self.assertIn("its own phrase", text)
        self.assertIn("(cd .. && npm ci --ignore-scripts --no-audit)", commands())

    def test_the_wait_comes_from_the_receipts(self):
        found = [c for c in commands() if "walkthrough execute-after" in c]
        self.assertEqual(len(found), 1)
        self.assertIn('--token "$TOKEN_ADDRESS" --chain-id 11155111 ', found[0])
        self.assertIn("export TOKEN_ADDRESS=<address>", commands())
        self.assertIn("contracts/broadcast/Walkthrough.s.sol/11155111/", found[0])

    def test_the_cache_is_deleted_last(self):
        self.assertEqual(commands()[-1], "rm -rf cache/DeployFast.s.sol/11155111 cache/Walkthrough.s.sol/11155111 "
                                         "cache/Checks.s.sol/11155111")

    def test_the_deploy_output_is_what_the_script_returns(self):
        # Forge prints a named return value as `<name>: contract <Type> <address>`.
        script = (ROOT / "contracts" / "script" / "DeployFast.s.sol").read_text(encoding="utf-8")
        self.assertIn("function run() external returns (FastRecoveryToken token)", script)
        self.assertIn("`token: contract FastRecoveryToken <address>`", "\n".join(section()))

    def test_release_steps_are_named_as_such(self):
        # The section has numbered lists of its own, so "step 8 above" is ambiguous.
        self.assertNotRegex("\n".join(section()), r"(?i)(?<!release )step \d+ above")

    def test_the_gas_it_needs_is_the_measured_one(self):
        # Sepolia's rules, not anvil's older ones: the deployment alone is about 29 million (#161).
        self.assertIn("about 32 million gas", "\n".join(section()))

    def test_a_rehearsal_never_runs_beside_an_unfinished_release_run(self):
        skill = (ROOT / "skills" / "testnet-deployment" / "SKILL.md").read_text(encoding="utf-8")
        for text in ("\n".join(section()), skill):
            self.assertRegex(text, r"\| \*\*Fork rehearsal\*\* \|.*Not in the release checkout from its step 6 until its evidence is committed")

    def test_every_run_checks_the_balance_before_it_deploys(self):
        text = "\n".join(section())
        every = text[text.index("**Every fast run**"):]
        self.assertLess(every.index("cast balance "), every.index("forge script script/DeployFast.s.sol"))
        self.assertIn("press Ctrl-C", every)
        # The other way round can pay for two tokens: the stopped run's deployment may have been mined.
        self.assertLess(every.index("with `--resume` added"), every.index("`--start-fresh`"))

    def test_verification_is_release_step_7_for_the_fast_token(self):
        release = [line.strip() for line in README.read_text(encoding="utf-8").splitlines()
                   if line.strip().startswith("forge verify-contract <address> ")]
        self.assertEqual(len(release), 1)
        self.assertEqual([c for c in commands() if c.startswith("forge verify-contract ")], [
            release[0].replace("<address>", '"$TOKEN_ADDRESS"').replace(
                "src/TwoFactorToken.sol:TwoFactorToken", "script/fast/FastRecoveryToken.sol:FastRecoveryToken")])

    def test_the_smoke_test_names_the_steps_that_the_owner_runs_for_it(self):
        every = "\n".join(section()).split("**Every fast run**")[1]
        steps = [re.findall(r"(?m)^(\d+)\. ", every[:every.index(command)])[-1] for command in
                 ("forge script script/DeployFast.s.sol", "forge verify-contract ", "rm -rf cache/DeployFast.s.sol")]
        guide = (ROOT / "docs" / "smoke-testing.md").read_text(encoding="utf-8")
        self.assertIn('"Sepolia: a fast run", steps {}, {} and {})'.format(*steps), guide)

    def test_values_fit_the_script(self):
        text = "\n".join(section())
        script = (ROOT / "contracts" / "script" / "DeployFast.s.sol").read_text(encoding="utf-8")
        self.assertIn("MIN_DELAY = 5 minutes;", script)
        self.assertIn("MAX_DELAY = 1 hours;", script)
        self.assertIn("`RECOVERY_DELAY=600`", text)
        self.assertIn("The limits are 300 and 3600.", text)
        self.assertRegex(text, r"TOKEN_NAME='TEST [^']+'")


class TestWhichRun(unittest.TestCase):
    def test_the_readme_and_the_skill_name_the_same_three_runs(self):
        skill = (ROOT / "skills" / "testnet-deployment" / "SKILL.md").read_text(encoding="utf-8")
        for text in ("\n".join(section()), skill):
            for run in RUNS:
                with self.subTest(run=run):
                    self.assertRegex(text, rf"\| \*\*{run}\*\* \|")
            self.assertIn("each change of the contract's bytecode", text)
            self.assertRegex(text, r"\| \*\*Fast run\*\* \|.*\| None \|")
            self.assertIn("never release evidence", text)

    def test_every_rule_about_records_names_the_exception(self):
        for name, rule in (("skills/testnet-deployment/SKILL.md", r"\*\*Every public deployment gets a record\*\*.*"),
                           ("CLAUDE.md", r"One JSON record per public deployment.*"),
                           ("deployments/README.md", r"One folder per network, one JSON record per deployed contract.*")):
            with self.subTest(name=name):
                line = re.search(rule, (ROOT / name).read_text(encoding="utf-8")).group(0)
                self.assertIn("fast token", line)

    def test_the_env_template_names_the_fast_values(self):
        text = (ROOT / "deploy.env.example").read_text(encoding="utf-8")
        self.assertIn("DeployFast.s.sol", text)
        self.assertIn("300 (5 minutes) to 3600 (1 hour)", text)


if __name__ == "__main__":
    unittest.main()
