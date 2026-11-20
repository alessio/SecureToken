"""The mutation runner's patterns (S1.3c, #40): `cicheck.mutant_patterns`.

`contracts/run_mutants.py` applies a mutant by replacing its pattern in the token, and skips a
mutant whose pattern does not occur exactly once. The module reads the runner's `MUTANTS` table
without running the runner, and checks that each pattern occurs once, inside the function that
the mutant is meant to change. It needs no Foundry, so a thread can run it before it pushes a
change to the token (S2.2, #7).

1. `load_mutants` reads the table statically, and rejects anything but a literal list of
   `(name, pattern, replacement)` strings whose names start with distinct ids `E<n>`.
2. `function_body` finds a Solidity function's body, ignoring braces in comments and strings.
3. `pattern_problems` reports every problem of every mutant.
4. The committed runner and token have no problems with the table `SCOPES`.
5. E1 removes `enroll`'s device-signature check, and nothing else (the Adviser's decision on #37:
   https://github.com/alessio/SecureToken/issues/37#issuecomment-7020607516).
"""
import dataclasses
import os
import tempfile
import unittest
from pathlib import Path

from cicheck.mutant_patterns import Mutant, function_body, load_mutants, pattern_problems

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER = REPO_ROOT / "contracts" / "run_mutants.py"
TOKEN = REPO_ROOT / "contracts" / "src" / "TwoFactorToken.sol"

# The function each mutant changes (#40). A mutant added to the runner fails
# RepositoryPatternsTest until its function is added here.
SCOPES = {"E1": "enroll", "E2": "enroll", "E3": "enroll", "E4": "enroll",
          "E5": "setGuardian", "E6": "secureTransfer"}

# The committed multi-line patterns, with their newlines and indentation.
E3_PATTERN = "nonces[account] = nonce + 1;\n        authenticatorOf[account] = authenticator_;"
E5_PATTERN = ("bytes32 structHash = keccak256(abi.encode(SET_GUARDIAN_TYPEHASH, account, "
              "newGuardian, nonce, deadline));\n"
              "        _authorize(account, structHash, nonce, deadline, sig);")
E6_PATTERN = ("if (authenticatorOf[from] == address(0)) revert Locked();\n"
              "        bytes32 structHash = keccak256(abi.encode(TRANSFER_TYPEHASH")


def runner(*entries):
    """A runner source whose MUTANTS table holds `entries`, written as Python literals."""
    return "MUTANTS = [\n" + "".join(f" {e!r},\n" for e in entries) + "]\n"


class LoadMutantsTest(unittest.TestCase):
    """Test case 1."""

    def test_the_committed_runner_gives_six_mutants_in_order(self):
        mutants = load_mutants(RUNNER.read_text(encoding="utf-8"))
        self.assertEqual([m.id for m in mutants], ["E1", "E2", "E3", "E4", "E5", "E6"])
        for m in mutants:
            with self.subTest(mutant=m.id):
                self.assertIsInstance(m, Mutant)
                self.assertTrue(m.name.startswith(m.id + " "), m.name)
        by_id = {m.id: m for m in mutants}
        self.assertEqual(by_id["E1"].name, "E1 enroll without device signature check")
        self.assertEqual(by_id["E3"].pattern, E3_PATTERN)
        self.assertEqual(by_id["E3"].replacement, "authenticatorOf[account] = authenticator_;")
        self.assertEqual(by_id["E5"].pattern, E5_PATTERN)
        self.assertEqual(by_id["E6"].pattern, E6_PATTERN)
        self.assertEqual(by_id["E6"].replacement,
                         "bytes32 structHash = keccak256(abi.encode(TRANSFER_TYPEHASH")

    def test_the_fields_of_a_mutant(self):
        [m] = load_mutants(runner(("E7 a mutant", "check();", "")))
        self.assertEqual(m, Mutant(id="E7", name="E7 a mutant", pattern="check();",
                                   replacement=""))

    def test_a_mutant_is_frozen(self):
        [m] = load_mutants(runner(("E7 a mutant", "check();", "")))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            m.pattern = "other();"

    def test_the_runner_is_read_without_running_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = os.path.join(tmp, "ran")
            source = (f"import subprocess\nopen({marker!r}, 'w').write('ran')\n"
                      "subprocess.run(['forge', 'test'])\n"
                      "raise SystemExit('the runner ran')\n"
                      + runner(("E1 a", "x", "")) +
                      "raise RuntimeError('the runner ran')\n")
            self.assertEqual(load_mutants(source), (Mutant("E1", "E1 a", "x", ""),))
            self.assertFalse(os.path.exists(marker))

    def test_no_top_level_mutants_is_an_error(self):
        for source in ["", "OTHER = [('E1 a', 'x', '')]\n",
                       "def table():\n    MUTANTS = [('E1 a', 'x', '')]\n    return MUTANTS\n"]:
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    load_mutants(source)

    def test_two_mutants_assignments_are_an_error(self):
        for second in ["MUTANTS = [('E2 b', 'y', '')]\n", "MUTANTS += [('E2 b', 'y', '')]\n"]:
            with self.subTest(second=second):
                with self.assertRaises(ValueError):
                    load_mutants(runner(("E1 a", "x", "")) + second)

    def test_a_value_that_is_not_a_literal_is_an_error(self):
        for value in ["OTHER", "make()", "[m for m in OTHER]", "[('E1 a', PATTERN, '')]",
                      "[('E1 a', 'x', '')] + OTHER", "(('E1 a', 'x', ''),)"]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    load_mutants(f"MUTANTS = {value}\n")

    def test_an_entry_that_is_not_a_3_tuple_is_an_error(self):
        for entry in [("E1 a", "x"), ("E1 a", "x", "", ""), ["E1 a", "x", ""], "E1 a"]:
            with self.subTest(entry=entry):
                with self.assertRaises(ValueError):
                    load_mutants(runner(entry))

    def test_an_element_that_is_not_a_string_is_an_error(self):
        for entry in [("E1 a", "x", 1), ("E1 a", None, ""), (1, "x", ""), ("E1 a", b"x", "")]:
            with self.subTest(entry=entry):
                with self.assertRaises(ValueError):
                    load_mutants(runner(entry))

    def test_a_name_without_an_id_is_an_error(self):
        for name in ["enroll without device signature check", "E1enroll", "E1", "e1 enroll",
                     "E enroll", " E1 enroll", "X1 enroll"]:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    load_mutants(runner((name, "x", "")))

    def test_a_repeated_id_is_an_error(self):
        with self.assertRaises(ValueError):
            load_mutants(runner(("E1 a", "x", ""), ("E2 b", "y", ""), ("E1 c", "z", "")))

    def test_a_runner_that_does_not_parse_is_an_error(self):
        with self.assertRaises(ValueError):
            load_mutants("MUTANTS = [\n")


TWO_FUNCTIONS = """\
contract C {
    function enrollFoo(uint256 a) external {
        if (a == 0) { revert(); }
    }

    function enroll(address a, uint256 n)
        external
        onlyOwner
        nonReentrant(1)
        returns (bool)
    {
        if (n == 0) {
            revert Bad();
        }
        return true;
    }

    function other() internal {
        x = 1;
    }
}
"""
ENROLL_BODY = """{
        if (n == 0) {
            revert Bad();
        }
        return true;
    }"""

BRACES_IN_TEXT = """\
contract C {
    function f() public {
        string memory s = "}";  // }
        string memory t = '}';
        string memory u = "a \\" }";
        /* } { }
           } */
        g();
    }

    function h() public { k(); }
}
"""
F_BODY = BRACES_IN_TEXT[BRACES_IN_TEXT.index("{\n        string"):BRACES_IN_TEXT.index("\n\n")]


class FunctionBodyTest(unittest.TestCase):
    """Test case 2."""

    def test_the_span_of_a_body_after_a_modifier_list(self):
        start, end = function_body(TWO_FUNCTIONS, "enroll")
        self.assertEqual(TWO_FUNCTIONS[start:end], ENROLL_BODY)

    def test_each_function_has_its_own_body(self):
        start, end = function_body(TWO_FUNCTIONS, "other")
        self.assertEqual(TWO_FUNCTIONS[start:end], "{\n        x = 1;\n    }")
        start, end = function_body(TWO_FUNCTIONS, "enrollFoo")
        self.assertEqual(TWO_FUNCTIONS[start:end],
                         "{\n        if (a == 0) { revert(); }\n    }")

    def test_braces_in_strings_and_comments_do_not_count(self):
        self.assertTrue(F_BODY.endswith("g();\n    }"), F_BODY)
        start, end = function_body(BRACES_IN_TEXT, "f")
        self.assertEqual(BRACES_IN_TEXT[start:end], F_BODY)
        start, end = function_body(BRACES_IN_TEXT, "h")
        self.assertEqual(BRACES_IN_TEXT[start:end], "{ k(); }")

    def test_a_missing_function_is_an_error(self):
        with self.assertRaises(ValueError):
            function_body(TWO_FUNCTIONS, "disable")

    def test_a_function_declared_twice_is_an_error(self):
        source = TWO_FUNCTIONS.replace("function other()", "function enroll()")
        with self.assertRaises(ValueError):
            function_body(source, "enroll")

    def test_unbalanced_braces_are_an_error(self):
        for source in ["contract C {\n    function f() public {\n        if (x) { y(); }\n",
                       "contract C {\n    function f() public {\n        y(); // }\n"]:
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    function_body(source, "f")

    def test_enroll_does_not_match_a_longer_name(self):
        source = TWO_FUNCTIONS.replace("function enroll(", "function enrollBar(")
        with self.assertRaises(ValueError):
            function_body(source, "enroll")

    def test_a_declaration_without_a_body_is_an_error(self):
        with self.assertRaises(ValueError):
            function_body("interface I {\n    function f() external;\n}\n", "f")

    def test_a_declaration_without_a_body_does_not_take_the_next_body(self):
        source = ("abstract contract A {\n    function f() external virtual;\n\n"
                  "    function g() external { h(); }\n}\n")
        with self.assertRaises(ValueError):
            function_body(source, "f")

    def test_a_name_that_is_not_an_identifier_is_an_error(self):
        # Without the check, an empty name would match an unnamed function, such as a
        # pre-0.6 fallback, and return its body.
        source = TWO_FUNCTIONS.replace("contract C {\n",
                                       "contract C {\n    function () external { g(); }\n")
        for name in ["", " ", "enroll(", "en roll", "1enroll", "enroll.*"]:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    function_body(source, name)

    def test_a_name_in_a_comment_or_string_is_not_a_declaration(self):
        source = ("// function enroll(address) is below\n"
                  "string constant S = \"function enroll(\";\n" + TWO_FUNCTIONS)
        start, end = function_body(source, "enroll")
        self.assertEqual(source[start:end], ENROLL_BODY)


FIXTURE_TOKEN = """\
contract T {
    function enroll(address a) external {
        check(a);
        mark(a);
        bump();
    }

    function setGuardian(address g) external {
        guardian = g;
        bump();
    }
}
"""
FIXTURE_SCOPES = {"E1": "enroll", "E2": "setGuardian", "E3": "enroll"}


def mutant(mid, pattern, replacement=""):
    return Mutant(mid, f"{mid} a mutant", pattern, replacement)


class PatternProblemsTest(unittest.TestCase):
    """Test case 3."""

    def problems(self, *mutants, scopes=FIXTURE_SCOPES):
        return pattern_problems(mutants, FIXTURE_TOKEN, scopes)

    def test_a_valid_table_has_no_problems(self):
        self.assertEqual(self.problems(mutant("E1", "check(a);"),
                                       mutant("E2", "guardian = g;"),
                                       mutant("E3", "mark(a);\n        bump();", "bump();")), [])

    def test_a_pattern_that_does_not_occur_once(self):
        for pattern, count in [("missing();", 0), ("bump();", 2)]:
            with self.subTest(count=count):
                [problem] = self.problems(mutant("E1", pattern))
                self.assertIn("E1", problem)
                self.assertIn(f"pattern count {count}", problem)

    def test_a_no_op_mutant(self):
        [problem] = self.problems(mutant("E1", "check(a);", "check(a);"))
        self.assertIn("E1", problem)

    def test_a_mutant_missing_from_the_scopes(self):
        [problem] = self.problems(mutant("E4", "check(a);"))
        self.assertIn("E4", problem)

    def test_a_function_that_the_token_lacks(self):
        [problem] = self.problems(mutant("E1", "check(a);"), scopes={"E1": "disable"})
        self.assertIn("E1", problem)
        self.assertIn("disable", problem)

    def test_a_function_that_the_token_defines_twice(self):
        token = FIXTURE_TOKEN.replace("function setGuardian(", "function enroll(")
        [problem] = pattern_problems([mutant("E1", "check(a);")], token, {"E1": "enroll"})
        self.assertIn("E1", problem)
        self.assertIn("enroll", problem)

    def test_a_pattern_outside_its_function(self):
        spanning = "bump();\n    }\n\n    function setGuardian(address g) external {\n        guardian"
        for pattern in ["guardian = g;", spanning, "contract T {"]:
            with self.subTest(pattern=pattern):
                [problem] = self.problems(mutant("E1", pattern))
                self.assertIn("E1", problem)
                self.assertIn("enroll", problem)

    def test_a_whole_function_is_not_inside_its_body(self):
        whole = FIXTURE_TOKEN[FIXTURE_TOKEN.index("function enroll"):FIXTURE_TOKEN.index("\n\n")]
        [problem] = self.problems(mutant("E1", whole))
        self.assertIn("E1", problem)

    def test_a_pattern_that_takes_a_brace_of_the_body_is_not_inside_it(self):
        # Deleting a brace of the body breaks the build, and the runner reports a mutant that
        # does not compile as SURVIVED (#8). So the pattern must lie strictly between them.
        for pattern in ["{\n        check(a);", "mark(a);\n        bump();\n    }"]:
            with self.subTest(pattern=pattern):
                self.assertEqual(FIXTURE_TOKEN.count(pattern), 1)
                [problem] = self.problems(mutant("E1", pattern))
                self.assertIn("E1", problem)
                self.assertIn("enroll", problem)

    def test_the_place_is_checked_only_when_the_count_is_1(self):
        # bump(); occurs in enroll, then in setGuardian (E2's function): the count is the only
        # problem, even though the first occurrence lies outside setGuardian.
        [problem] = self.problems(mutant("E2", "bump();"))
        self.assertIn("pattern count 2", problem)

    def test_every_mutant_is_reported(self):
        problems = self.problems(mutant("E1", "missing();"),
                                 mutant("E2", "guardian = g;", "guardian = g;"),
                                 mutant("E3", "guardian = g;"),
                                 mutant("E4", "check(a);"))
        self.assertEqual(len(problems), 4, problems)
        for problem, mid in zip(problems, ["E1", "E2", "E3", "E4"]):
            self.assertTrue(problem.startswith(mid + ":"), problem)


class RepositoryPatternsTest(unittest.TestCase):
    """Test case 4: the committed runner and token, with the table above."""

    def test_every_mutant_applies_once_inside_its_function(self):
        mutants = load_mutants(RUNNER.read_text(encoding="utf-8"))
        token = TOKEN.read_text(encoding="utf-8")
        self.assertEqual(pattern_problems(mutants, token, SCOPES), [])


class E1Test(unittest.TestCase):
    """Test case 5: E1 removes `enroll`'s device-signature check, and only that."""

    def test_e1_removes_the_check_in_enroll_and_nothing_else(self):
        token = TOKEN.read_text(encoding="utf-8")
        e1 = {m.id: m for m in load_mutants(RUNNER.read_text(encoding="utf-8"))}["E1"]
        start, end = function_body(token, "enroll")
        self.assertEqual(token[start:end].count("_checkAuthenticatorSignature("), 1)

        mutated = token.replace(e1.pattern, e1.replacement)
        m_start, m_end = function_body(mutated, "enroll")
        self.assertEqual(mutated[m_start:m_end].count("_checkAuthenticatorSignature("), 0)
        self.assertEqual(mutated[:m_start].encode("utf-8"), token[:start].encode("utf-8"))
        self.assertEqual(mutated[m_end:].encode("utf-8"), token[end:].encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
