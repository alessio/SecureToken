"""Spec #66, CI: the `test` and `deps` jobs of ci.yml run this tool; CLAUDE.md §5 lists its commands."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def job(name):
    lines = CI.splitlines()
    start = lines.index(f"  {name}:")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() and not lines[i].startswith("   ")),
               len(lines))
    return "\n".join(lines[start:end])


class TestWiring(unittest.TestCase):
    def test_test_job_runs_the_unit_tests_and_the_check(self):
        t = job("test")
        self.assertIn("      - name: Deploy tool unit tests\n"
                      "        run: PYTHONPATH=tools/deploy python -m unittest discover -s tools/deploy/tests -v", t)
        self.assertIn("      - name: Check deployment records and release artefacts\n"
                      "        run: python tools/deploy/deploy_tool.py check", t)

    def test_deps_job_exports_and_verifies_after_the_contracts_build(self):
        d = job("deps")
        self.assertIn("      - name: Release artefacts reproduce the build", d)
        self.assertGreater(d.index("Release artefacts reproduce the build"), d.index("forge build (contracts)"))
        step = d[d.index("      - name: Release artefacts reproduce the build"):]
        self.assertIn("artefacts export --artifact contracts/out/TwoFactorToken.sol/TwoFactorToken.json "
                      "--project contracts", step)
        self.assertIn("artefacts verify --dir", step)
        self.assertIn("DEPLOY_TOOL_SOLC", step)
        self.assertIn("releases/*/artefacts/", step)
        self.assertRegex(step, r"find .*\.svm.* -name solc-0\.8\.24")
        self.assertIn("exit 1", step)
        self.assertIn("unittest discover -s tools/deploy/tests", step)

    def test_deps_job_diffs_the_export_against_the_release_while_the_token_is_unchanged(self):
        """Spec #68 test 4: a fresh export equals releases/v0.1.0-testnet/artefacts at the release's token.

        The block is asserted verbatim and contiguous, so an inverted guard, `|| true`, a commented-out diff,
        a removed hash echo (the log line RELEASE.md cites) or a hard-coded hash each fail.
        """
        step = job("deps")
        step = step[step.index("      - name: Release artefacts reproduce the build"):]
        step = step[:step.index("      - name: forge build (enterprise)")]
        block = (
            "          token=$(sha256sum contracts/src/TwoFactorToken.sol | cut -d' ' -f1)\n"
            '          echo "sha256sum contracts/src/TwoFactorToken.sol: $token"\n'
            '          if [ "$token" = "d136e621a15211cc174ab5bc606fcad23ef43c4ce86e01148cd74d568c30eb53" ]; then\n'
            '            diff -r "$out" releases/v0.1.0-testnet/artefacts\n'
            "          fi\n")
        self.assertIn(block, step + "\n")
        diffs = [line for line in step.splitlines() if "diff -r" in line]
        self.assertEqual(len(diffs), 1)
        self.assertFalse(diffs[0].lstrip().startswith("#"))
        self.assertFalse(diffs[0].rstrip().endswith("|| true"))
        # The diff comes after the fresh export is verified, and before the loop over committed releases.
        self.assertLess(step.index('artefacts verify --dir "$out"'), step.index(block))
        self.assertLess(step.index(block), step.index("for d in releases/*/artefacts/; do"))

    def test_claude_md_lists_the_commands(self):
        text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("PYTHONPATH=tools/deploy python3 -m unittest discover -s tools/deploy/tests", text)
        self.assertIn("python3 tools/deploy/deploy_tool.py check", text)


if __name__ == "__main__":
    unittest.main()
