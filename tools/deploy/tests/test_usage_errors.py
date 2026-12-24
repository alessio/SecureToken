"""Bug #90: a usage error never prints what was typed, because a mistyped option can be followed by a secret."""
import contextlib
import io
import subprocess
import sys
import unittest

from deploytool.cli import _HANDLERS, _parser
from tests.helpers import FIXTURES, FULL_COMMIT, RELEASE, SCRIPT

VALUE = "0x" + "5ec7e7" * 10 + "abcd"
HIDDEN = "error: unrecognised argument (not shown)"
# Every subcommand with its required arguments, so that parsing gets as far as the argument it does not know.
VALID = {
    ("record", "build"): ["--broadcast", "b", "--artifact", "a", "--network", "n", "--release", "r", "--commit", "c"],
    ("record", "walkthrough"): ["--record", "r", "--broadcast", "b"],
    ("record", "checks"): ["--record", "r", "--log", "l"],
    ("walkthrough", "execute-after"): ["--token", "0x" + "1" * 40, "--chain-id", "1", "--broadcast", "b"],
    ("check",): [],
    ("artefacts", "export"): ["--artifact", "a", "--project", "p", "--out", "o"],
    ("artefacts", "verify"): ["--dir", "d", "--solc", "s"],
    ("sums", "write"): ["d"],
    ("sums", "check"): ["d"],
}


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


class TestUsageErrors(unittest.TestCase):
    def assert_hidden(self, args, *typed):
        r = run(*args)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(r.stdout, "")
        for text in (VALUE, *typed):
            self.assertNotIn(text, r.stderr)
        self.assertIn("usage: deploy_tool.py", r.stderr)
        self.assertIn(HIDDEN, r.stderr)

    def test_the_table_covers_every_subcommand(self):
        self.assertEqual({tuple(p for p in key if p) for key in _HANDLERS}, set(VALID))

    def test_an_unknown_option_and_its_value_are_not_shown(self):
        for cmd, valid in VALID.items():
            for typed in (["--tokne", VALUE], [f"--tokne={VALUE}"]):
                with self.subTest(cmd=cmd, typed=len(typed)):
                    self.assert_hidden([*cmd, *valid, *typed], "tokne")

    def test_the_usage_line_is_the_subcommands(self):
        """#104: the option's name is hidden, so the usage line is what helps to find the typo."""
        for cmd, valid in VALID.items():
            usage = " ".join(["usage: deploy_tool.py", *cmd, "[-h]"])
            for typed in (["--tokne", VALUE], [f"--tokne={VALUE}"], [VALUE], ["--tokne=zebra1 zebra2"]):
                with self.subTest(cmd=cmd, typed=typed):
                    r = run(*cmd, *valid, *typed)
                    self.assertEqual((r.returncode, r.stdout), (2, ""))
                    self.assertTrue(r.stderr.startswith(usage), r.stderr)
                    self.assertIn(HIDDEN, r.stderr)
                    for text in (VALUE, "tokne", "zebra"):
                        self.assertNotIn(text, r.stderr)

    def test_a_value_that_starts_with_a_dash_gets_the_subcommands_usage_line(self):
        r = run("sums", "check", "--", "-x")
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("usage: deploy_tool.py sums check [-h]"), r.stderr)

    def test_an_unknown_option_before_the_subcommand_is_not_shown(self):
        self.assert_hidden([f"--tokne={VALUE}", "check"], "tokne")
        self.assert_hidden(["--tokne", VALUE, "check"], "tokne")
        self.assert_hidden(["sums", f"--tokne={VALUE}", "check", "d"], "tokne")

    def test_an_unknown_network_is_not_shown(self):
        """#104: --network is a valid place, but a key pasted there by mistake must not be printed."""
        for value in (VALUE, VALUE.removeprefix("0x"), "sepolia " + VALUE):
            with self.subTest(value=value):
                r = run("record", "build", "--broadcast", str(FIXTURES / "run-latest.json"),
                        "--artifact", str(FIXTURES / "artifact.json"), "--network", value,
                        "--release", RELEASE, "--commit", FULL_COMMIT)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertEqual(r.stderr, "error: this network may not have a record (allowed: sepolia)\n")

    def test_an_unknown_option_with_spaces_in_its_value_is_not_shown(self):
        """argparse reads these as plain values, so they can take the place of DIR or of an option's value."""
        phrase = "zebra1 zebra2 zebra3"
        for typed in (f"--tokne={phrase}", f"--tokne {phrase}", f"-t={phrase}"):
            for cmd, valid in VALID.items():
                values = [i for i, arg in enumerate(valid) if not arg.startswith("--")]
                lines = [[*valid, typed]] + [[*valid[:i], typed, *valid[i + 1:]] for i in values]
                if cmd == ("check",):
                    lines.append(["--repo", typed])
                for args in lines:
                    with self.subTest(cmd=cmd, args=args):
                        r = run(*cmd, *args)
                        self.assertEqual(r.returncode, 2, r.stdout)
                        for text in ("zebra", "tokne", "-t="):
                            self.assertNotIn(text, r.stdout + r.stderr)

    def test_no_value_may_start_with_a_dash(self):
        """With --option=-x argparse always takes -x as the value, so this reaches every option."""
        lines = [["check", "--repo=-x"], ["sums", "write", "--", "-x"], ["sums", "check", "--", "-x"],
                 ["record", "walkthrough", *VALID[("record", "walkthrough")], "--broadcast=-x"]]  # a later list item
        for cmd, valid in VALID.items():
            lines += [[*cmd, *valid[:i], f"{arg}=-x", *valid[i + 2:]]
                      for i, arg in enumerate(valid) if arg.startswith("--")]
        for args in lines:
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                _parser().parse_args(args)

    def test_a_message_that_is_not_on_the_list_is_not_shown(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            _parser().error(f"a new message: {VALUE}")
        self.assertEqual(caught.exception.code, 2)
        self.assertNotIn(VALUE, err.getvalue())
        self.assertIn(HIDDEN, err.getvalue())

    def test_a_stray_positional_is_not_shown(self):
        for cmd, valid in VALID.items():
            with self.subTest(cmd=cmd):
                self.assert_hidden([*cmd, *valid, VALUE])

    def test_an_unknown_subcommand_is_not_shown(self):
        for group in ([], ["record"], ["walkthrough"], ["artefacts"], ["sums"]):
            with self.subTest(group=group):
                self.assert_hidden([*group, VALUE])

    def test_a_value_given_to_a_flag_is_not_shown(self):
        for cmd in (("record", "walkthrough"), ("record", "checks")):
            with self.subTest(cmd=cmd):
                self.assert_hidden([*cmd, *VALID[cmd], f"--replace={VALUE}"])
        for cmd in VALID:
            with self.subTest(cmd=cmd):
                self.assert_hidden([*cmd, f"--help={VALUE}"])
        r = run("check", f"-h{VALUE}")  # argparse shows the help here, so only the output matters
        self.assertNotIn(VALUE, r.stdout + r.stderr)

    def test_an_abbreviated_option_is_unknown(self):
        cmd = ("record", "walkthrough")
        self.assert_hidden([*cmd, *VALID[cmd], f"--re={VALUE}"])  # more than one option starts with --re
        self.assert_hidden(["check", "--r", VALUE])  # only --repo does
        self.assert_hidden(["check", f"--rep={VALUE}"])

    def test_missing_arguments_are_still_named_without_what_was_typed(self):
        r = run("walkthrough", "execute-after", "--tokne", VALUE)
        self.assertEqual(r.returncode, 2)
        self.assertIn("the following arguments are required: --token, --chain-id, --broadcast", r.stderr)
        self.assertNotIn(VALUE, r.stderr)
        self.assertNotIn("tokne", r.stderr)

    def test_messages_without_typed_text_are_kept(self):
        r = run("check", "--repo")
        self.assertEqual(r.returncode, 2)
        self.assertIn("argument --repo: expected one argument", r.stderr)
        r = run("walkthrough", "execute-after", "--token", "t", "--chain-id", VALUE, "--broadcast", "b")
        self.assertEqual(r.returncode, 2)
        self.assertIn("argument --chain-id: not a chain id (decimal digits only)", r.stderr)
        self.assertNotIn(VALUE, r.stderr)

    def test_typed_text_that_imitates_a_kept_message_is_not_shown(self):
        for tail in ("argument --repo: expected one argument", "\nargument --repo: expected one argument"):
            self.assert_hidden(["check", VALUE + tail])
            self.assert_hidden(["record", "walkthrough", *VALID[("record", "walkthrough")],
                                f"--replace={VALUE}: expected one argument"])


if __name__ == "__main__":
    unittest.main()
