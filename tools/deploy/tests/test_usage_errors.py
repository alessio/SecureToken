"""Bug #90: a usage error never prints what was typed, because a mistyped option can be followed by a secret."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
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
    ("fast-token", "write"): [],
    ("fast-token", "check"): [],
    ("sums", "write"): ["d"],
    ("sums", "check"): ["d"],
}


def run(*args, columns=None):
    env = None if columns is None else {**os.environ, "COLUMNS": str(columns)}
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)


def build_args(**changed):
    """A `record build` line that works, with some values changed."""
    a = {"broadcast": str(FIXTURES / "run-latest.json"), "artifact": str(FIXTURES / "artifact.json"),
         "network": "sepolia", "release": RELEASE, "commit": FULL_COMMIT, **changed}
    return ["record", "build", *(x for k, v in a.items() for x in (f"--{k}", v))]


class TestUsageErrors(unittest.TestCase):
    def assert_usage(self, r, *cmd):
        """The usage line is that of `cmd`, wherever argparse wraps it (it wraps to the terminal's width)."""
        self.assertEqual(r.returncode, 2, r.stdout)
        usage = " ".join(["usage: deploy_tool.py", *cmd, "[-h]"])
        self.assertTrue(" ".join(r.stderr.split()).startswith(usage), r.stderr)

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
            for typed in (["--tokne", VALUE], [f"--tokne={VALUE}"], [VALUE], ["--tokne=zebra1 zebra2"]):
                with self.subTest(cmd=cmd, typed=typed):
                    r = run(*cmd, *valid, *typed)
                    self.assertEqual(r.stdout, "")
                    self.assert_usage(r, *cmd)
                    self.assertIn(HIDDEN, r.stderr)
                    for text in (VALUE, "tokne", "zebra"):
                        self.assertNotIn(text, r.stderr)

    def test_a_value_that_starts_with_a_dash_gets_the_subcommands_usage_line(self):
        self.assert_usage(run("sums", "check", "--", "-x"), "sums", "check")

    def test_the_usage_line_is_recognised_in_a_narrow_terminal(self):
        for cmd, valid in VALID.items():
            for columns in (20, 40, 200):
                with self.subTest(cmd=cmd, columns=columns):
                    self.assert_usage(run(*cmd, *valid, "--tokne", VALUE, columns=columns), *cmd)

    def test_an_option_before_the_subcommand_gets_the_usage_line_of_its_level(self):
        for cmd, valid in VALID.items():
            for level in range(len(cmd)):
                with self.subTest(cmd=cmd, level=level):
                    r = run(*cmd[:level], f"--tokne={VALUE}", *cmd[level:], *valid)
                    self.assert_usage(r, *cmd[:level])

    def test_an_unknown_option_before_the_subcommand_is_not_shown(self):
        self.assert_hidden([f"--tokne={VALUE}", "check"], "tokne")
        self.assert_hidden(["--tokne", VALUE, "check"], "tokne")
        self.assert_hidden(["sums", f"--tokne={VALUE}", "check", "d"], "tokne")

    def test_an_unknown_network_is_not_shown(self):
        """#104: --network is a valid place, but a key pasted there by mistake must not be printed."""
        for value in (VALUE, VALUE.removeprefix("0x"), "sepolia " + VALUE):
            with self.subTest(value=value):
                r = run(*build_args(network=value))
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertEqual(r.stderr, "error: this network may not have a record (allowed: sepolia)\n")

    def test_a_release_that_is_not_a_version_tag_is_not_shown(self):
        """#110: the record holds the release, so a key pasted there would be printed, or written with --out."""
        key = VALUE.removeprefix("0x")
        for value in (VALUE, key, f"v{key}", f"v0.1.0-{key}", f"v0.1.{key}", f"{RELEASE} {key}", f"{RELEASE}\n{key}",
                      f"{RELEASE}\n", f"../{RELEASE}", "v0.1", "0.1.0", "v0.1.0-", "v0.1.0-Testnet",
                      "v0.1.0-" + "a" * 17, "v0.1." + "1" * 5, "v0.1.\u0661", "zebra1 zebra2", "",
                      "v" + "1" * 5 + ".0.0", "v0.1.0-rc." + "1" * 5, "v0-1-0", "v0.1.0-a1b"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "record.json")
                for extra in ([], ["--out", out]):
                    r = run(*build_args(release=value), *extra)
                    self.assertEqual((r.returncode, r.stdout), (2, ""))
                    self.assertEqual(r.stderr, "error: release must be a version tag, for example v0.1.0-testnet\n")
                self.assertFalse(os.path.exists(out))

    def test_a_version_tag_is_accepted_as_a_release(self):
        for value in (RELEASE, "v0.2.0-poc", "v0.2.0", "v1.10.0-rc.1", "v1.10.0-rc1", "v2026.12.24"):
            with self.subTest(value=value):
                r = run(*build_args(release=value))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["release"], value)

    def test_an_option_pasted_with_another_dash_or_a_leading_space_is_not_shown(self):
        """#110: argparse knows only a leading "-", so it takes these as plain values, for example as DIR."""
        starts = ["\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212", "\ufe58", "\ufe63", "\uff0d",
                  " --", "\t--", "\n--", "\u00a0--", "\u200b--", "\ufeff--", " \u2014", " \u200b \u2013",
                  "\u2028--", "\u2029--", "\u00ad\u00ad", "\u00ad", " \u2053", "\u207b", "\u208b"]
        for start in starts:
            for typed in (f"{start}tokne={VALUE}", f"{start}tokne=zebra1 zebra2"):
                for args in (["sums", "check", typed], ["sums", "write", typed], ["check", "--repo", typed],
                             ["record", "walkthrough", "--record", "r", "--broadcast", typed]):
                    with self.subTest(args=args):
                        err = io.StringIO()
                        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                            _parser().parse_args(args)
                        self.assertEqual(caught.exception.code, 2)
                        self.assertIn(HIDDEN, err.getvalue())
                        for text in (VALUE, "zebra", "tokne"):
                            self.assertNotIn(text, err.getvalue())

    def test_a_path_with_a_dash_elsewhere_is_accepted(self):
        for path in ("a-b", "a \u2013 b", "./-dir", "./\u2014dir", " dir", "/x/ -y", "\udcff-dir", ".", ""):
            with self.subTest(path=path):
                self.assertEqual(_parser().parse_args(["sums", "check", path]).dir, path)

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
