"""Spec #72 (D1.3c): walkthrough and revert-check evidence into the deployment record.

The fixtures in fixtures/evidence/ are the real output of D1.3a's and D1.3b's scripts on a local anvil
chain (31337); how they were made is in the Fixtures section of tools/deploy/README.md."""
import contextlib
import copy
import io
import json
import os
import re
import threading
import unittest
from pathlib import Path
from unittest import mock

from deploytool import cli, evidence
from deploytool.keccak import keccak256
from deploytool.repo_check import repo_problems

from tests.helpers import (FIXTURES, TOOL_DIR, TmpCase, expected_record, make_repo, readme_md, release_md,
                           write)

EVID = FIXTURES / "evidence"
TOKEN = "0xaaF273Ae0509Ee3258c1d69afe6261cC7BF347c2"
CHAIN = 31337
DEV = {"devnet": {"chainId": CHAIN, "explorer": "https://explorer.invalid"}}
STEPS = ["holder-enroll", "holder-to-alice", "alice-enroll", "alice-to-clare", "clare-enroll", "clare-spends-all",
         "recovery-propose", "recovery-veto", "recovery-repropose", "recovery-execute", "alice-spends-new-device"]
FUND = ("fund-alice", "fund-clare", "fund-guardian")
SIGNATURES = {
    "enroll": "enroll(address,address,address,uint256,uint256,bytes)",
    "secureTransfer": "secureTransfer(address,address,uint256,uint256,uint256,bytes)",
    "proposeRecovery": "proposeRecovery(address,address)",
    "cancelRecovery": "cancelRecovery(address)",
    "executeRecovery": "executeRecovery(address)",
}
CHECKS = {"replay": "BadNonce", "expired": "Expired", "collision-enroll": "InvalidAuthenticator",
          "collision-recovery": "InvalidAuthenticator", "locked-transfer": "Locked",
          "two-factor-required": "TwoFactorRequired", "early-execute": "RecoveryNotReady",
          "revoked-device": "BadSignature"}
CHECK_ORDER = list(CHECKS)


def run(name):
    with open(EVID / name, encoding="utf-8") as f:
        return json.load(f)


def waiting_and_complete():
    return [run("walk-waiting.json"), run("walk-complete.json")]


def interrupted():
    return [run(f"interrupted-{i}.json") for i in (1, 2, 3)]


def log_lines(name):
    return (EVID / name).read_text(encoding="utf-8").split("\n")


def both_logs():
    return log_lines("checks-waiting.log") + log_lines("checks-complete.log")


def expected_from(runs):
    """The eleven entries, worked out from the raw files with no help from the tool."""
    out = []
    for r in sorted(runs, key=lambda r: r["timestamp"]):
        receipts = {x["transactionHash"]: x for x in r["receipts"]}
        for sid, tx in zip(r["returns"]["steps"]["value"].split(" "), r["transactions"]):
            if sid.startswith("fund-"):
                continue
            out.append({"step": sid, "txHash": tx["hash"], "blockNumber": int(receipts[tx["hash"]]["blockNumber"], 16)})
    return out


def run_with(r, steps, txs):
    """A copy of run `r` holding `txs` (transactions of any run) under the step ids `steps`."""
    out = copy.deepcopy(r)
    out["returns"]["steps"]["value"] = " ".join(steps)
    out["transactions"] = [copy.deepcopy(t[0]) for t in txs]
    out["receipts"] = [copy.deepcopy(t[1]) for t in txs]
    return out


def pairs(r):
    receipts = {x["transactionHash"]: x for x in r["receipts"]}
    return {sid: (tx, receipts[tx["hash"]]) for sid, tx in zip(r["returns"]["steps"]["value"].split(" "), r["transactions"])}


class TestWalkthroughEntries(unittest.TestCase):
    def test_1_waiting_and_complete_runs_give_the_eleven_steps_in_order(self):
        runs = waiting_and_complete()
        got = evidence.walkthrough_entries(runs, TOKEN, CHAIN)
        self.assertEqual([e["step"] for e in got], STEPS)
        self.assertEqual(got, expected_from(runs))
        for e in got:
            self.assertEqual(list(e), ["step", "txHash", "blockNumber"])
            self.assertIs(type(e["blockNumber"]), int)
            self.assertRegex(e["txHash"], r"0x[0-9a-f]{64}")

    def test_1_runs_are_ordered_by_timestamp_not_by_argument_order(self):
        runs = waiting_and_complete()
        self.assertEqual(evidence.walkthrough_entries(runs[::-1], TOKEN, CHAIN), expected_from(runs))

    def test_1_the_arguments_are_not_changed(self):
        runs = waiting_and_complete()
        before = copy.deepcopy(runs)
        evidence.walkthrough_entries(runs, TOKEN, CHAIN)
        self.assertEqual(runs, before)

    def test_1_token_is_matched_ignoring_case(self):
        got = evidence.walkthrough_entries(waiting_and_complete(), TOKEN.lower(), CHAIN)
        self.assertEqual([e["step"] for e in got], STEPS)

    def test_2_an_interrupted_run_and_its_resumed_runs_give_the_same_steps(self):
        got = evidence.walkthrough_entries(interrupted(), TOKEN, CHAIN)
        self.assertEqual([e["step"] for e in got], STEPS)
        self.assertEqual(got, expected_from(interrupted()))

    def test_the_table_has_the_eleven_ids_with_signature_and_state(self):
        table = evidence.WALKTHROUGH_STEPS
        self.assertEqual([row[0] for row in table], STEPS)
        sigs = [row[1] for row in table]
        self.assertEqual(sigs, [SIGNATURES[k] for k in (
            "enroll", "secureTransfer", "enroll", "secureTransfer", "enroll", "secureTransfer",
            "proposeRecovery", "cancelRecovery", "proposeRecovery", "executeRecovery", "secureTransfer")])
        states = {row[0]: row[2] for row in table}
        self.assertEqual([row[2] for row in table],
                         ["Enrolled", "Locked", "Enrolled", "Locked", "Enrolled", None, "Recovering", None,
                          "Recovering", None, None])
        self.assertEqual(states["holder-to-alice"], "Locked")
        self.assertEqual(states["alice-enroll"], "Enrolled")
        self.assertEqual(states["recovery-propose"], "Recovering")
        self.assertEqual(states["recovery-repropose"], "Recovering")
        self.assertTrue(set(states.values()) <= {"Locked", "Enrolled", "Recovering", None})

    def test_the_interrupted_pair_pairs_each_step_with_its_own_transaction(self):
        # run 1 stopped after recovery-propose: the veto and re-proposal are in run 2.
        r1, r2, _ = interrupted()
        self.assertEqual(r1["returns"]["steps"]["value"].split(" ")[-1], "recovery-propose")
        self.assertEqual(r2["returns"]["steps"]["value"], "recovery-veto recovery-repropose")
        got = {e["step"]: e for e in evidence.walkthrough_entries(interrupted(), TOKEN, CHAIN)}
        self.assertEqual(got["recovery-veto"]["txHash"], r2["transactions"][0]["hash"])


class TestWalkthroughErrors(unittest.TestCase):
    def fails(self, runs, *words, chain=CHAIN, token=TOKEN):
        with self.assertRaises(ValueError) as cm:
            evidence.walkthrough_entries(runs, token, chain)
        for w in words:
            self.assertRegex(str(cm.exception), w)
        return str(cm.exception)

    def test_3_a_step_list_longer_than_the_transactions(self):
        a, b = waiting_and_complete()
        a["returns"]["steps"]["value"] += " recovery-execute"
        self.fails([a, b], "step ids", "transactions")

    def test_3_a_step_list_shorter_than_the_transactions(self):
        a, b = waiting_and_complete()
        a["returns"]["steps"]["value"] = " ".join(a["returns"]["steps"]["value"].split(" ")[:-1])
        self.fails([a, b], "step ids", "transactions")

    def test_3_a_failed_receipt(self):
        a, b = waiting_and_complete()
        a["receipts"][3]["status"] = "0x0"
        self.fails([a, b], "status", "alice-enroll")

    def test_3_a_transaction_without_a_receipt(self):
        a, b = waiting_and_complete()
        del a["receipts"][3]
        self.fails([a, b], "receipt", "alice-enroll")

    def test_3_a_receipt_listed_twice(self):
        a, b = waiting_and_complete()
        a["receipts"].append(copy.deepcopy(a["receipts"][3]))
        self.fails([a, b], "receipt", "alice-enroll")

    def test_3_a_step_that_calls_the_wrong_function(self):
        a, b = waiting_and_complete()
        a["transactions"][a["returns"]["steps"]["value"].split(" ").index("recovery-veto")]["function"] = \
            "proposeRecovery(address,address)"
        self.fails([a, b], "recovery-veto", "function")

    def test_3_a_step_without_a_function(self):
        a, b = waiting_and_complete()
        a["transactions"][0]["function"] = None
        self.fails([a, b], "holder-enroll", "function")

    def test_3_a_token_step_sent_to_another_address(self):
        a, b = waiting_and_complete()
        a["transactions"][3]["transaction"]["to"] = "0x" + "11" * 20
        self.fails([a, b], "alice-enroll", r"\bto\b")

    def test_3_a_token_step_sent_to_another_address_with_a_matching_receipt(self):
        a, b = waiting_and_complete()
        other = "0x" + "11" * 20
        a["transactions"][3]["transaction"]["to"] = other
        a["receipts"][3]["to"] = other
        msg = self.fails([a, b], "alice-enroll", r"\bto\b")
        self.assertIn("not the token", msg)

    def test_3_two_runs_with_the_same_timestamp(self):
        a, b = waiting_and_complete()
        b["timestamp"] = a["timestamp"]
        self.fails([a, b], "timestamp")

    def test_3_a_fund_step_sent_to_the_token(self):
        a, b = waiting_and_complete()
        ids = a["returns"]["steps"]["value"].split(" ")
        i = ids.index("fund-alice")
        a["transactions"][i]["transaction"]["to"] = TOKEN.lower()
        self.fails([a, b], "fund-alice")

    def test_3_a_fund_step_that_carries_calldata(self):
        a, b = waiting_and_complete()
        i = a["returns"]["steps"]["value"].split(" ").index("fund-clare")
        a["transactions"][i]["transaction"]["input"] = "0xdeadbeef"
        self.fails([a, b], "fund-clare")

    def test_3_a_run_from_another_chain(self):
        a, b = waiting_and_complete()
        a["chain"] = 1
        self.fails([a, b], "chain")

    def test_3_the_wanted_chain_is_checked_too(self):
        self.fails(waiting_and_complete(), "chain", chain=11155111)

    def test_3_recovery_execute_missing(self):
        a, b = waiting_and_complete()
        pa = pairs(b)
        b = run_with(b, ["alice-spends-new-device"], [pa["alice-spends-new-device"]])
        self.fails([a, b], "recovery-execute")

    def test_3_a_step_that_never_ran(self):
        a, _ = waiting_and_complete()
        self.fails([a], "alice-spends-new-device|recovery-execute")

    def test_3_alice_enroll_twice(self):
        a, b = waiting_and_complete()
        pb, pa = pairs(b), pairs(a)
        b = run_with(b, ["alice-enroll", "recovery-execute", "alice-spends-new-device"],
                     [pa["alice-enroll"], pb["recovery-execute"], pb["alice-spends-new-device"]])
        self.fails([a, b], "alice-enroll", "repeated")

    def test_3_a_whole_run_given_twice(self):
        a, b = waiting_and_complete()
        c = copy.deepcopy(a)
        c["timestamp"] += 1
        self.fails([a, c, b], "holder-enroll", "repeated")

    def test_3_steps_out_of_order(self):
        a, b = waiting_and_complete()
        pa = pairs(a)
        ids = ["holder-to-alice", "holder-enroll"]
        a = run_with(a, ids, [pa["holder-to-alice"], pa["holder-enroll"]])
        self.fails([a, b], "holder-enroll|holder-to-alice")

    def test_3_an_unknown_step_id(self):
        a, b = waiting_and_complete()
        ids = a["returns"]["steps"]["value"].split(" ")
        ids[0] = "holder-enrol"
        a["returns"]["steps"]["value"] = " ".join(ids)
        self.fails([a, b], "holder-enrol")

    def test_3_no_runs_at_all(self):
        self.fails([], "run")

    def test_3_not_a_run(self):
        self.fails([[], {}], "run")
        self.fails([{"chain": CHAIN}], "run|steps")

    def test_3_a_bad_token_or_chain_argument(self):
        self.fails(waiting_and_complete(), "token", token="0x1234")
        with self.assertRaises(ValueError):
            evidence.walkthrough_entries(waiting_and_complete(), TOKEN, "31337")

    def test_3_a_malformed_block_number(self):
        a, b = waiting_and_complete()
        a["receipts"][0]["blockNumber"] = "not hex"
        self.fails([a, b], "blockNumber", "holder-enroll")

    def test_3_a_transaction_hash_that_is_not_lower_case_hex(self):
        a, b = waiting_and_complete()
        a["transactions"][0]["hash"] = a["transactions"][0]["hash"].upper().replace("0X", "0x")
        a["receipts"][0]["transactionHash"] = a["transactions"][0]["hash"]
        self.fails([a, b], "holder-enroll", "hash")

    def test_3_a_repeated_transaction_hash(self):
        a, b = waiting_and_complete()
        a["transactions"][1]["hash"] = a["transactions"][0]["hash"]
        self.fails([a, b], "hash")


def _topic(signature):
    return "0x" + keccak256(signature.encode()).hex()


class TestRecoveryProposedEvidence(unittest.TestCase):
    """Reviewer advice on #67: executeAfter comes from the RecoveryProposed event in the receipt."""

    def fails(self, runs, *words):
        with self.assertRaises(ValueError) as cm:
            evidence.walkthrough_entries(runs, TOKEN, CHAIN)
        for w in words:
            self.assertRegex(str(cm.exception), w)

    def test_the_event_topic_is_the_one_in_the_fixtures(self):
        a, _ = waiting_and_complete()
        _, rc = pairs(a)["recovery-propose"]
        self.assertIn(_topic("RecoveryProposed(address,address,uint64)"), [lg["topics"][0] for lg in rc["logs"]])

    def test_execute_after_is_read_from_the_receipts(self):
        runs = waiting_and_complete()
        got = evidence.recovery_execute_after(runs, TOKEN, CHAIN)
        self.assertEqual(list(got), ["recovery-propose", "recovery-repropose"])
        for step in got:
            _, rc = pairs(runs[0])[step]
            data = [lg["data"] for lg in rc["logs"] if lg["topics"][0] == _topic("RecoveryProposed(address,address,uint64)")]
            self.assertEqual(got[step], int(data[0], 16))
        # the second wait is twice as long as the first (one veto)
        self.assertGreater(got["recovery-repropose"], got["recovery-propose"])

    def test_execute_after_for_the_interrupted_runs(self):
        got = evidence.recovery_execute_after(interrupted(), TOKEN, CHAIN)
        self.assertEqual(list(got), ["recovery-propose", "recovery-repropose"])

    def test_the_execution_must_be_after_it(self):
        a, b = waiting_and_complete()
        after = evidence.recovery_execute_after([a, b], TOKEN, CHAIN)["recovery-repropose"]
        _, rc = pairs(b)["recovery-execute"]
        stamps = [lg for lg in rc["logs"] if "blockTimestamp" in lg]
        self.assertTrue(stamps, "the fixture's receipt logs carry blockTimestamp")
        self.assertGreaterEqual(int(stamps[0]["blockTimestamp"], 16), after)
        for lg in rc["logs"]:
            lg["blockTimestamp"] = hex(after - 1)
        self.fails([a, b], "recovery-execute", "executeAfter")

    def test_a_proposal_receipt_without_the_event(self):
        a, b = waiting_and_complete()
        _, rc = pairs(a)["recovery-repropose"]
        rc["logs"] = [lg for lg in rc["logs"] if lg["topics"][0] != _topic("RecoveryProposed(address,address,uint64)")]
        self.fails([a, b], "recovery-repropose", "RecoveryProposed")

    def test_an_event_from_another_contract_does_not_count(self):
        a, b = waiting_and_complete()
        _, rc = pairs(a)["recovery-propose"]
        for lg in rc["logs"]:
            lg["address"] = "0x" + "22" * 20
        self.fails([a, b], "recovery-propose", "RecoveryProposed")

    def test_a_second_proposal_event_in_one_receipt(self):
        a, b = waiting_and_complete()
        _, rc = pairs(a)["recovery-propose"]
        rc["logs"].append(copy.deepcopy(rc["logs"][-1]))
        self.fails([a, b], "recovery-propose", "RecoveryProposed")

    def test_execute_after_names_the_missing_event(self):
        a, _ = waiting_and_complete()
        _, rc = pairs(a)["recovery-propose"]
        rc["logs"] = []
        with self.assertRaises(ValueError):
            evidence.recovery_execute_after([a], TOKEN, CHAIN)


class TestCheckEntries(unittest.TestCase):
    def test_4_both_logs_give_the_eight_checks_with_the_lowest_blocks(self):
        lines = both_logs()
        got = evidence.check_entries(lines, TOKEN)
        self.assertEqual([e["check"] for e in got], CHECK_ORDER)
        self.assertEqual({e["check"]: e["error"] for e in got}, CHECKS)
        self.assertEqual(evidence.REQUIRED_CHECKS, CHECKS)
        pat = re.compile(r"^  CHECK (\S+) \S+ block=(\d+) ")
        lowest = {}
        for ln in lines:
            m = pat.match(ln)
            if m:
                lowest[m[1]] = min(int(m[2]), lowest.get(m[1], 10 ** 12))
        self.assertEqual({e["check"]: e["block"] for e in got}, lowest)
        for e in got:
            self.assertEqual(list(e), ["check", "error", "block"])
            self.assertIs(type(e["block"]), int)

    def test_4_the_two_logs_differ_in_one_check_each(self):
        w, c = log_lines("checks-waiting.log"), log_lines("checks-complete.log")
        self.assertTrue(any(" early-execute " in ln for ln in w) and not any(" early-execute " in ln for ln in c))
        self.assertTrue(any(" revoked-device " in ln for ln in c) and not any(" revoked-device " in ln for ln in w))

    def test_4_the_first_line_per_id_wins_by_lowest_block(self):
        lines = both_logs()
        low = [ln.replace("block=13", "block=9", 1) if "CHECK replay " in ln else ln for ln in lines]
        self.assertEqual({e["check"]: e["block"] for e in evidence.check_entries(low, TOKEN)}["replay"], 9)
        # the same line later in the input, with a higher block, does not win
        later = lines + [ln.replace("block=13", "block=99") for ln in lines if "CHECK replay " in ln]
        self.assertEqual({e["check"]: e["block"] for e in evidence.check_entries(later, TOKEN)}["replay"], 13)

    def test_4_cast_commands_are_one_per_check_with_data_and_block(self):
        lines = both_logs()
        cmds = evidence.cast_commands(lines, TOKEN)
        self.assertEqual(len(cmds), 8)
        entries = evidence.check_entries(lines, TOKEN)
        for cmd, e in zip(cmds, entries):
            m = [ln for ln in lines if f"CHECK {e['check']} " in ln and f"block={e['block']} " in ln][0]
            parts = dict(re.findall(r"(from|to|data)=(\S+)", m))
            self.assertEqual(cmd, f'cast call --from {parts["from"]} {parts["to"]} {parts["data"]} '
                                  f'--block {e["block"]} --rpc-url "$SEPOLIA_RPC_URL"')
            self.assertIn(parts["data"], cmd)
            self.assertIn("--block", cmd)

    def test_4_the_lines_may_have_forges_indent_or_none(self):
        lines = [ln[2:] if ln.startswith("  CHECK ") else ln for ln in both_logs()]
        self.assertEqual([e["check"] for e in evidence.check_entries(lines, TOKEN)], CHECK_ORDER)

    def test_4_other_lines_are_ignored(self):
        noise = ["Compiler run successful!", "", "== Logs ==", "  resume after 1 (2 s from now)", "CHECKSUM ok",
                 "checks done"]
        self.assertEqual(len(evidence.check_entries(noise + both_logs() + noise, TOKEN)), 8)

    def test_4_a_carriage_return_at_the_end_is_tolerated(self):
        lines = [ln + "\r" for ln in both_logs()]
        self.assertEqual(len(evidence.check_entries(lines, TOKEN)), 8)


class TestCheckErrors(unittest.TestCase):
    def fails(self, lines, *words, token=TOKEN):
        with self.assertRaises(ValueError) as cm:
            evidence.check_entries(lines, token)
        for w in words:
            self.assertRegex(str(cm.exception), w)

    def without(self, check):
        return [ln for ln in both_logs() if f"CHECK {check} " not in ln]

    def test_5_a_required_check_absent(self):
        self.fails(self.without("replay"), "replay")

    def test_5_each_required_check_is_needed(self):
        for check in CHECK_ORDER:
            with self.subTest(check=check):
                self.fails(self.without(check), check)

    def test_5_the_wrong_error(self):
        lines = [ln.replace("CHECK replay BadNonce", "CHECK replay Expired") for ln in both_logs()]
        self.fails(lines, "replay", "BadNonce", "Expired")

    def test_5_the_wrong_error_on_a_later_line_too(self):
        lines = both_logs() + [ln.replace("BadNonce", "Locked") for ln in both_logs() if "CHECK replay " in ln]
        self.fails(lines, "replay")

    def test_5_to_is_another_address(self):
        other = "0x" + "33" * 20
        lines = [re.sub(r"to=0x[0-9a-fA-F]{40}", f"to={other}", ln) if "CHECK expired " in ln else ln
                 for ln in both_logs()]
        self.fails(lines, "expired", r"\bto\b")

    def test_5_a_malformed_check_line(self):
        bad = ["  CHECK replay BadNonce block=13 from=0xE553 to=0xaaF273Ae0509Ee3258c1d69afe6261cC7BF347c2 data=0x00"]
        self.fails(both_logs() + bad, "CHECK")

    def test_5_each_kind_of_malformed_line(self):
        good = [ln for ln in both_logs() if "CHECK replay " in ln][0]
        variants = {
            "no block": good.replace("block=13", "block="),
            "block with letters": good.replace("block=13", "block=1x"),
            "upper-case data": re.sub(r"data=0x[0-9a-f]+", lambda m: m[0].upper().replace("0X", "0x"), good),
            "odd data": good + "0",
            "short from": re.sub(r"from=0x[0-9a-fA-F]{40}", "from=0x12", good),
            "lower-case error": good.replace("BadNonce", "badNonce"),
            "trailing text": good + " extra",
            "upper-case id": good.replace("CHECK replay", "CHECK Replay"),
            "extra indent": "  " + good,
            "tab": good.replace("CHECK replay", "CHECK\treplay"),
        }
        for name, line in variants.items():
            with self.subTest(name):
                self.fails([line], "CHECK")

    def test_5_a_line_with_a_second_line_break_character_is_not_split(self):
        good = [ln for ln in both_logs() if "CHECK replay " in ln][0]
        self.fails([good + "\x0b"], "CHECK")

    def test_5_no_lines_at_all(self):
        self.fails([], "replay|check")

    def test_5_a_bad_token_argument(self):
        self.fails(both_logs(), "token", token="not an address")


class TestCastCommandsErrors(unittest.TestCase):
    def test_the_same_errors_as_check_entries(self):
        with self.assertRaises(ValueError):
            evidence.cast_commands([], TOKEN)


def _out(fn, *args, **kw):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args, **kw)
    return code, out.getvalue(), err.getvalue()


def main(argv):
    return _out(cli.main, argv, networks=DEV)


def dev_record(**kw):
    rec = expected_record()
    rec.update(network="devnet", chainId=CHAIN, address=TOKEN, blockNumber=1)
    rec.update(kw)
    return rec


def dev_repo(root, record=None):
    """A temporary repository with the record at deployments/devnet/ and its release folder."""
    root = Path(root)
    write(root / "README.md", readme_md())
    rec = dev_record() if record is None else record
    write(root / "deployments" / "devnet" / "TwoFactorToken.json", json.dumps(rec, indent=2) + "\n")
    write(root / "releases" / rec.get("release", "v0.1.0-testnet") / "RELEASE.md", release_md())
    return root, root / "deployments" / "devnet" / "TwoFactorToken.json"


def broadcast_args(*names):
    return [x for n in names for x in ("--broadcast", str(EVID / n))]


class TestCli(TmpCase):
    def test_6_record_walkthrough_writes_the_file(self):
        _, rec = dev_repo(self.tmp)
        code, out, err = main(["record", "walkthrough", "--record", str(rec),
                               *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual((code, err), (0, ""), out)
        text = rec.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("}\n"))
        written = json.loads(text)
        self.assertEqual(text, json.dumps(written, indent=2) + "\n")
        self.assertEqual(written["walkthrough"], expected_from(waiting_and_complete()))
        self.assertEqual(written["revertChecks"], [])
        self.assertEqual({k: v for k, v in written.items() if k != "walkthrough"},
                         {k: v for k, v in dev_record().items() if k != "walkthrough"})

    def test_6_a_second_time_without_replace_is_2_and_the_file_is_unchanged(self):
        _, rec = dev_repo(self.tmp)
        args = ["record", "walkthrough", "--record", str(rec), *broadcast_args("walk-waiting.json", "walk-complete.json")]
        self.assertEqual(main(args)[0], 0)
        before = rec.read_bytes()
        code, out, err = main(args)
        self.assertEqual(code, 2)
        self.assertIn("error:", err)
        self.assertIn("--replace", err)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_replace_overwrites(self):
        _, rec = dev_repo(self.tmp)
        args = ["record", "walkthrough", "--record", str(rec), *broadcast_args("interrupted-1.json", "interrupted-2.json",
                                                                                "interrupted-3.json")]
        self.assertEqual(main(args)[0], 0)
        stale = json.loads(rec.read_text(encoding="utf-8"))
        stale["walkthrough"][0]["blockNumber"] += 1
        rec.write_text(json.dumps(stale, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(main(args)[0], 2)
        self.assertEqual(main(args + ["--replace"])[0], 0)
        self.assertEqual(json.loads(rec.read_text(encoding="utf-8"))["walkthrough"], expected_from(interrupted()))

    def test_6_a_run_from_another_chain_is_2_and_the_file_is_unchanged(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        other = run("walk-waiting.json")
        other["chain"] = 1
        bad = write(self.tmp / "other-chain.json", json.dumps(other))
        code, out, err = main(["record", "walkthrough", "--record", str(rec), "--broadcast", str(bad),
                               "--broadcast", str(EVID / "walk-complete.json")])
        self.assertEqual(code, 2)
        self.assertIn("chain", err)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_bad_inputs_are_2_and_the_file_is_unchanged(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        junk = write(self.tmp / "junk.json", "{nope")
        cases = {
            "not json": ["--broadcast", str(junk)],
            "missing file": ["--broadcast", str(self.tmp / "nope.json")],
            "one run only": broadcast_args("walk-waiting.json"),
            "a directory": ["--broadcast", str(self.tmp)],
        }
        for name, extra in cases.items():
            with self.subTest(name):
                code, out, err = main(["record", "walkthrough", "--record", str(rec), *extra])
                self.assertEqual(code, 2, (out, err))
                self.assertIn("error:", err)
                self.assertEqual(rec.read_bytes(), before)

    def test_6_a_missing_or_unusable_record_is_2(self):
        args = broadcast_args("walk-waiting.json", "walk-complete.json")
        self.assertEqual(main(["record", "walkthrough", "--record", str(self.tmp / "nope.json"), *args])[0], 2)
        notjson = write(self.tmp / "deployments" / "devnet" / "TwoFactorToken.json", "[1]")
        self.assertEqual(main(["record", "walkthrough", "--record", str(notjson), *args])[0], 2)
        elsewhere = write(self.tmp / "TwoFactorToken.json", json.dumps(dev_record()))
        self.assertEqual(main(["record", "walkthrough", "--record", str(elsewhere), *args])[0], 2)

    def test_6_the_record_must_name_a_network_the_tool_allows(self):
        # the default networks (sepolia only) refuse a devnet record: no test network leaks into the real tool
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        code, _, err = _out(cli.main, ["record", "walkthrough", "--record", str(rec),
                                       *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(code, 1)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_the_record_with_no_such_fields_is_2(self):
        _, rec = dev_repo(self.tmp, record={"contract": "TwoFactorToken"})
        before = rec.read_bytes()
        code, _, err = main(["record", "walkthrough", "--record", str(rec),
                             *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(code, 2)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_a_problem_after_the_update_is_1_and_nothing_is_written(self):
        _, rec = dev_repo(self.tmp, record=dev_record(blockNumber=10 ** 6))
        before = rec.read_bytes()
        code, out, err = main(["record", "walkthrough", "--record", str(rec),
                               *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(code, 1, err)
        self.assertIn("before the deployment block", out)
        self.assertIn("walkthrough[", out)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_symlinks_are_refused(self):
        _, rec = dev_repo(self.tmp)
        link = self.tmp / "link.json"
        link.symlink_to(EVID / "walk-waiting.json")
        code, _, err = main(["record", "walkthrough", "--record", str(rec), "--broadcast", str(link),
                             "--broadcast", str(EVID / "walk-complete.json")])
        self.assertEqual(code, 2)
        self.assertIn("symlink", err)
        real = self.tmp / "real.json"
        real.write_bytes(rec.read_bytes())
        rec.unlink()
        rec.symlink_to(real)
        code, _, err = main(["record", "walkthrough", "--record", str(rec),
                             *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(code, 2)
        self.assertIn("symlink", err)
        self.assertEqual(json.loads(real.read_text(encoding="utf-8"))["walkthrough"], [])

    def test_6_no_temporary_file_is_left_behind(self):
        _, rec = dev_repo(self.tmp)
        main(["record", "walkthrough", "--record", str(rec), *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(sorted(p.name for p in rec.parent.iterdir()), ["TwoFactorToken.json"])

    def test_6_record_checks_writes_the_file_and_prints_the_cast_commands(self):
        _, rec = dev_repo(self.tmp)
        code, out, err = main(["record", "checks", "--record", str(rec),
                               "--log", str(EVID / "checks-waiting.log"), "--log", str(EVID / "checks-complete.log")])
        self.assertEqual((code, err), (0, ""), out)
        written = json.loads(rec.read_text(encoding="utf-8"))
        self.assertEqual(written["revertChecks"], evidence.check_entries(both_logs(), TOKEN))
        self.assertEqual(written["walkthrough"], [])
        self.assertEqual(rec.read_text(encoding="utf-8"), json.dumps(written, indent=2) + "\n")
        cmds = [ln for ln in out.split("\n") if ln.startswith("cast call ")]
        self.assertEqual(cmds, evidence.cast_commands(both_logs(), TOKEN))
        self.assertEqual(len(cmds), 8)

    def test_6_record_checks_refuses_a_second_time_and_replace_works(self):
        _, rec = dev_repo(self.tmp)
        args = ["record", "checks", "--record", str(rec), "--log", str(EVID / "checks-waiting.log"),
                "--log", str(EVID / "checks-complete.log")]
        self.assertEqual(main(args)[0], 0)
        before = rec.read_bytes()
        code, out, err = main(args)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("--replace", err)
        self.assertEqual(rec.read_bytes(), before)
        self.assertEqual(main(args + ["--replace"])[0], 0)

    def test_6_record_checks_with_one_log_is_2_and_the_file_is_unchanged(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        code, out, err = main(["record", "checks", "--record", str(rec), "--log", str(EVID / "checks-waiting.log")])
        self.assertEqual(code, 2)
        self.assertIn("revoked-device", err)
        self.assertEqual(out, "")
        self.assertEqual(rec.read_bytes(), before)

    def test_6_record_checks_for_another_token_is_2(self):
        _, rec = dev_repo(self.tmp, record=dev_record(address="0x" + "5" * 40))
        before = rec.read_bytes()
        code, _, err = main(["record", "checks", "--record", str(rec), "--log", str(EVID / "checks-waiting.log"),
                             "--log", str(EVID / "checks-complete.log")])
        self.assertEqual(code, 2)
        self.assertIn("to", err)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_record_checks_with_a_malformed_line_prints_nothing(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        bad = write(self.tmp / "bad.log", "\n".join(both_logs() + ["  CHECK oops"]))
        code, out, err = main(["record", "checks", "--record", str(rec), "--log", str(bad)])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(rec.read_bytes(), before)

    def test_6_a_problem_after_the_checks_update_is_1_and_nothing_is_written(self):
        _, rec = dev_repo(self.tmp, record=dev_record(blockNumber=10 ** 6))
        before = rec.read_bytes()
        code, out, err = main(["record", "checks", "--record", str(rec), "--log", str(EVID / "checks-waiting.log"),
                               "--log", str(EVID / "checks-complete.log")])
        self.assertEqual(code, 1, err)
        self.assertIn("revertChecks[", out)
        self.assertEqual(rec.read_bytes(), before)

    def test_6_the_help_lists_the_new_commands_and_no_key_or_url_option(self):
        for cmd in (["record", "walkthrough"], ["record", "checks"]):
            with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()) as out:
                cli.main([*cmd, "--help"])
            self.assertEqual(cm.exception.code, 0)
            text = out.getvalue()
            self.assertIn("--record", text)
            self.assertNotRegex(text, r"--(rpc|url|key|private|mnemonic|account|password)")


class TestWrittenRecord(TmpCase):
    def test_7_the_written_record_passes_the_record_checks_and_the_repo_check(self):
        repo, rec = dev_repo(self.tmp)
        self.assertEqual(main(["record", "walkthrough", "--record", str(rec),
                               *broadcast_args("walk-waiting.json", "walk-complete.json")])[0], 0)
        self.assertEqual(main(["record", "checks", "--record", str(rec),
                               "--log", str(EVID / "checks-waiting.log"), "--log", str(EVID / "checks-complete.log")])[0], 0)
        written = json.loads(rec.read_text(encoding="utf-8"))
        from deploytool.record import record_problems
        self.assertEqual(record_problems(written, path="deployments/devnet/TwoFactorToken.json", repo_root=str(repo),
                                         networks=DEV), [])
        self.assertEqual(repo_problems(str(repo), networks=DEV), [])
        code, out, err = main(["check", "--repo", str(repo)])
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertEqual(len(written["walkthrough"]), 11)
        self.assertEqual(len(written["revertChecks"]), 8)

    def test_7_the_default_networks_still_refuse_a_devnet_folder(self):
        repo, _ = dev_repo(self.tmp)
        self.assertTrue(any("devnet" in p for p in repo_problems(str(repo))))

    def test_7_the_interrupted_runs_give_a_record_that_passes_too(self):
        repo, rec = dev_repo(self.tmp)
        self.assertEqual(main(["record", "walkthrough", "--record", str(rec),
                               *broadcast_args("interrupted-3.json", "interrupted-1.json", "interrupted-2.json")])[0], 0)
        self.assertEqual(repo_problems(str(repo), networks=DEV), [])

    def test_7_the_real_default_check_still_passes_on_a_sepolia_repo(self):
        repo = make_repo(self.tmp)
        self.assertEqual(repo_problems(str(repo)), [])


class TestStatic(unittest.TestCase):
    def test_8_evidence_reads_no_environment_and_starts_no_process(self):
        text = (TOOL_DIR / "deploytool" / "evidence.py").read_text(encoding="utf-8")
        for word in ("subprocess", "os.environ", "getenv", "environ", "popen", "os.system", "socket", "urllib",
                     "import os"):
            self.assertNotIn(word, text, word)

    def test_8_evidence_py_opens_no_file(self):
        text = (TOOL_DIR / "deploytool" / "evidence.py").read_text(encoding="utf-8")
        self.assertNotIn("open(", text)  # evidence.py works on parsed data; cli.py reads the files

    def test_8_the_reading_code_refuses_links(self):
        text = (TOOL_DIR / "deploytool" / "cli.py").read_text(encoding="utf-8")
        self.assertIn("is_link", text)

    def test_8_every_pattern_is_matched_in_full(self):
        text = (TOOL_DIR / "deploytool" / "evidence.py").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"\.match\(|\.search\(")


class TestReviewRound1(TmpCase):
    """Review of PR #81, round 1: bugs, surviving mutants and shape guards."""

    def tri(self):
        a, b = waiting_and_complete()
        c = copy.deepcopy(b)
        c["timestamp"] += 1
        tx, rc = copy.deepcopy(pairs(b)["alice-spends-new-device"])
        tx["hash"] = rc["transactionHash"] = "0x" + "ab" * 32
        return a, b, run_with(c, ["alice-spends-new-device"], [(tx, rc)])

    def test_a_step_after_the_eleventh_is_a_repeat_named_as_such(self):
        a, b, c = self.tri()
        for fn in (evidence.walkthrough_entries, evidence.recovery_execute_after):
            with self.subTest(fn.__name__), self.assertRaisesRegex(ValueError, "alice-spends-new-device.*repeated"):
                fn([a, b, c], TOKEN, CHAIN)

    def test_a_non_ascii_digit_in_a_block_is_malformed(self):
        good = [ln for ln in both_logs() if "CHECK replay " in ln][0]
        with self.assertRaisesRegex(ValueError, "CHECK"):
            evidence.check_entries([good.replace("block=13", "block=1\u0663")], TOKEN)

    def test_a_block_with_more_than_twenty_digits_is_malformed(self):
        good = [ln for ln in both_logs() if "CHECK replay " in ln][0]
        with self.assertRaisesRegex(ValueError, "CHECK"):
            evidence.check_entries([good.replace("block=13", "block=" + "1" * 21)], TOKEN)

    def test_logs_that_are_not_a_list_are_refused(self):
        for bad in (1, True, "x", {}, None):
            with self.subTest(bad=bad):
                a, b = waiting_and_complete()
                pairs(b)["recovery-execute"][1]["logs"] = bad
                with self.assertRaisesRegex(ValueError, "logs"):
                    evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_huge_block_number_is_refused_and_the_record_is_unchanged(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        a, b = waiting_and_complete()
        b["receipts"][1]["blockNumber"] = "0x" + "f" * 3700
        bad = write(self.tmp / "huge.json", json.dumps(b))
        code, _, err = main(["record", "walkthrough", "--record", str(rec), "--broadcast", str(EVID / "walk-waiting.json"),
                             "--broadcast", str(bad)])
        self.assertEqual(code, 2, err)
        self.assertEqual(rec.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "blockNumber"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_another_event_of_the_token_is_not_recovery_proposed(self):
        a, b = waiting_and_complete()
        pairs(a)["recovery-propose"][1]["logs"][0]["topics"][0] = _topic("Other(address,address,uint64)")
        with self.assertRaisesRegex(ValueError, "recovery-propose.*RecoveryProposed"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_malformed_recovery_proposed_event(self):
        for name, change in {"two topics": lambda lg: lg["topics"].pop(),
                             "short data": lambda lg: lg.update(data=lg["data"][:-2])}.items():
            with self.subTest(name):
                a, b = waiting_and_complete()
                change(pairs(a)["recovery-repropose"][1]["logs"][0])
                with self.assertRaisesRegex(ValueError, "recovery-repropose.*malformed"):
                    evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_execution_exactly_at_execute_after_is_allowed(self):
        a, b = waiting_and_complete()
        after = evidence.recovery_execute_after([a, b], TOKEN, CHAIN)["recovery-repropose"]
        for lg in pairs(b)["recovery-execute"][1]["logs"]:
            lg["blockTimestamp"] = hex(after)
        self.assertEqual([e["step"] for e in evidence.walkthrough_entries([a, b], TOKEN, CHAIN)], STEPS)

    def test_execute_after_from_the_waiting_run_alone(self):
        a, b = waiting_and_complete()
        self.assertEqual(evidence.recovery_execute_after([a], TOKEN, CHAIN),
                         evidence.recovery_execute_after([a, b], TOKEN, CHAIN))

    def test_lowest_block_wins_whatever_the_input_order(self):
        lines = log_lines("checks-complete.log") + log_lines("checks-waiting.log")
        self.assertEqual({e["check"]: e["block"] for e in evidence.check_entries(lines, TOKEN)}["replay"], 13)

    def test_a_receipt_that_names_another_to(self):
        a, b = waiting_and_complete()
        pairs(a)["alice-enroll"][1]["to"] = "0x" + "11" * 20
        with self.assertRaisesRegex(ValueError, "alice-enroll.*receipt"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_top_up_to_the_token_with_a_matching_receipt(self):
        a, b = waiting_and_complete()
        tx, rc = pairs(a)["fund-alice"]
        tx["transaction"]["to"] = rc["to"] = TOKEN.lower()
        with self.assertRaisesRegex(ValueError, "fund-alice.*token"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_the_same_timestamp_error_mentions_run_latest(self):
        a, b = waiting_and_complete()
        b["timestamp"] = a["timestamp"]
        with self.assertRaisesRegex(ValueError, "run-latest.json"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_failed_replace_leaves_the_record_whole_and_no_temp_file(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        with mock.patch.object(cli.os, "replace", side_effect=OSError(28, "No space left on device")):
            code, _, err = main(["record", "walkthrough", "--record", str(rec),
                                 *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(code, 2, err)
        self.assertEqual(rec.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in rec.parent.iterdir()), ["TwoFactorToken.json"])

    def test_an_input_over_the_limit_is_refused(self):
        _, rec = dev_repo(self.tmp)
        big = write(self.tmp / "big.log", "x" * 101)
        with mock.patch.object(cli, "MAX_INPUT_BYTES", 100):
            code, _, err = main(["record", "checks", "--record", str(rec), "--log", str(big)])
        self.assertEqual(code, 2)
        self.assertIn("larger than", err)

    def test_record_walkthrough_prints_both_execute_after_values(self):
        _, rec = dev_repo(self.tmp)
        code, out, _ = main(["record", "walkthrough", "--record", str(rec),
                             *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual(code, 0)
        for step, t in evidence.recovery_execute_after(waiting_and_complete(), TOKEN, CHAIN).items():
            self.assertIn(f"{step} executeAfter {t}", out)

    def test_a_fifo_is_refused_and_does_not_block(self):
        _, rec = dev_repo(self.tmp)
        fifo = self.tmp / "pipe.json"
        os.mkfifo(fifo)
        result = []
        t = threading.Thread(target=lambda: result.append(main(["record", "walkthrough", "--record", str(rec),
                                                                 "--broadcast", str(fifo)])), daemon=True)
        t.start()
        t.join(5)
        if t.is_alive():  # unblock the stuck open so the thread ends
            fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            os.close(fd)
            t.join(5)
            self.fail("a FIFO blocked the tool")
        self.assertEqual(result[0][0], 2)
        self.assertIn("regular file", result[0][2])

    def test_malformed_shapes_are_value_errors(self):
        def edit(f):
            def go(a, b):
                f(a)
                return [a, b]
            return go
        cases = {
            "timestamp text": edit(lambda a: a.update(timestamp="1")),
            "no returns": edit(lambda a: a.pop("returns")),
            "returns not object": edit(lambda a: a.update(returns=[])),
            "steps not text": edit(lambda a: a["returns"]["steps"].update(value=5)),
            "empty steps": edit(lambda a: a["returns"]["steps"].update(value="")),
            "transactions not list": edit(lambda a: a.update(transactions={})),
            "receipts not list": edit(lambda a: a.update(receipts=None)),
            "transaction not object": edit(lambda a: a["transactions"].__setitem__(0, [])),
            "inner transaction missing": edit(lambda a: a["transactions"][0].pop("transaction")),
            "hash not text": edit(lambda a: a["transactions"][0].update(hash=5)),
            "receipt entries not objects": edit(lambda a: a["receipts"].__setitem__(0, 7)),
            "block number missing": edit(lambda a: a["receipts"][0].pop("blockNumber")),
            "block number not hex": edit(lambda a: a["receipts"][0].update(blockNumber="12")),
            "to missing": edit(lambda a: a["transactions"][0]["transaction"].pop("to")),
            "to not an address": edit(lambda a: a["transactions"][0]["transaction"].update(to="0x12")),
            "chain as text": edit(lambda a: a.update(chain="31337")),
            "chain as bool": edit(lambda a: a.update(chain=True)),
            "event log not object": edit(lambda a: pairs(a)["recovery-propose"][1]["logs"].__setitem__(0, 1)),
            "event topics not list": edit(lambda a: pairs(a)["recovery-propose"][1]["logs"][0].update(topics="x")),
            "event topic not text": edit(lambda a: pairs(a)["recovery-propose"][1]["logs"][0].update(topics=[5, 1, 2])),
            "event data not text": edit(lambda a: pairs(a)["recovery-propose"][1]["logs"][0].update(data=5)),
            "event address missing": edit(lambda a: pairs(a)["recovery-propose"][1]["logs"][0].pop("address")),
        }
        # the message each row must raise, so that an earlier guard cannot satisfy it
        want = {"chain as text": "chain", "chain as bool": "chain", "empty steps": "is empty",
                "to not an address": "no 0x `to` address", "timestamp text": "timestamp",
                "no returns": "steps.value is missing", "block number not hex": "blockNumber"}
        for name, f in cases.items():
            with self.subTest(name):
                a, b = waiting_and_complete()
                with self.assertRaisesRegex(ValueError, want.get(name, ".")):
                    evidence.walkthrough_entries(f(a, b), TOKEN, CHAIN)

    def test_malformed_arguments_are_value_errors(self):
        for runs in (None, "x", {}, [None], [1]):
            with self.subTest(runs=runs), self.assertRaises(ValueError):
                evidence.walkthrough_entries(runs, TOKEN, CHAIN)
        for chain in (None, True, 1.5):
            with self.subTest(chain=chain), self.assertRaises(ValueError):
                evidence.walkthrough_entries(waiting_and_complete(), TOKEN, chain)
        for tok in (None, 5, "0x" + "g" * 40, TOKEN + "0"):
            with self.subTest(token=tok), self.assertRaises(ValueError):
                evidence.walkthrough_entries(waiting_and_complete(), tok, CHAIN)
            with self.assertRaises(ValueError):
                evidence.check_entries(both_logs(), tok)
        for lines in (None, "CHECK", [1], [None]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                evidence.check_entries(lines, TOKEN)

    def test_cli_record_shapes_are_exit_2(self):
        cases = {"no address": {k: v for k, v in dev_record().items() if k != "address"},
                 "chain as bool": dev_record(chainId=True), "chain as text": dev_record(chainId="31337"),
                 "address as number": dev_record(address=5)}
        for name, rec in cases.items():
            with self.subTest(name):
                root = self.sub(name.replace(" ", "-"))
                _, path = dev_repo(root, record=rec)
                before = path.read_bytes()
                code, _, err = main(["record", "walkthrough", "--record", str(path),
                                     *broadcast_args("walk-waiting.json", "walk-complete.json")])
                self.assertEqual(code, 2, err)
                self.assertEqual(path.read_bytes(), before)

    def test_cli_a_log_that_is_not_utf8_is_exit_2(self):
        _, rec = dev_repo(self.tmp)
        bad = self.tmp / "bad.log"
        bad.write_bytes(b"\xff\xfe")
        code, _, err = main(["record", "checks", "--record", str(rec), "--log", str(bad)])
        self.assertEqual(code, 2)
        self.assertIn("UTF-8", err)

    def test_cli_deeply_nested_json_is_exit_2(self):
        _, rec = dev_repo(self.tmp)
        deep = write(self.tmp / "deep.json", "[" * 100000 + "]" * 100000)
        code, _, _ = main(["record", "walkthrough", "--record", str(rec), "--broadcast", str(deep)])
        self.assertEqual(code, 2)

    def test_deployments_readme_names_the_step_alice_enroll(self):
        text = (TOOL_DIR.parent.parent / "deployments" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("enroll-alice", text)


class TestReviewRound2(TmpCase):
    """Review of PR #81, round 2: survivors on input-shape guards, each asserting its own message."""

    def test_a_bool_timestamp_is_refused(self):
        a, b = waiting_and_complete()
        a["timestamp"] = True
        with self.assertRaisesRegex(ValueError, "timestamp"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_float_chain_equal_to_the_wanted_one_is_refused(self):
        a, b = waiting_and_complete()
        a["chain"] = float(CHAIN)
        with self.assertRaisesRegex(ValueError, "chain"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_top_up_to_that_is_not_an_address_is_refused(self):
        a, b = waiting_and_complete()
        tx, receipt = pairs(a)["fund-alice"]
        tx["transaction"]["to"] = receipt["to"] = "0x12"
        with self.assertRaisesRegex(ValueError, "fund-alice.*`to`"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_top_up_that_names_a_function_is_refused(self):
        a, b = waiting_and_complete()
        pairs(a)["fund-alice"][0]["function"] = "transfer(address,uint256)"
        with self.assertRaisesRegex(ValueError, "fund-alice.*top-up"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_a_check_underscore_word_is_other_text(self):
        self.assertEqual(len(evidence.check_entries(both_logs() + ["CHECK_NOTE x"], TOKEN)), 8)

    def test_a_line_separator_inside_a_check_line_is_malformed(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        lines = both_logs()
        i = next(k for k, ln in enumerate(lines) if "CHECK replay " in ln)
        lines[i] += "\u2028junk"
        log = write(self.tmp / "sep.log", "\n".join(lines))
        code, _, err = main(["record", "checks", "--record", str(rec), "--log", str(log)])
        self.assertEqual(code, 2, err)
        self.assertIn("malformed CHECK line", err)
        self.assertEqual(rec.read_bytes(), before)

    def test_a_link_that_appears_after_the_is_link_check_is_refused(self):
        _, rec = dev_repo(self.tmp)
        before = rec.read_bytes()
        link = self.tmp / "link.json"
        os.symlink(EVID / "walk-complete.json", link)
        with mock.patch.object(cli, "is_link", return_value=False):
            code, _, err = main(["record", "walkthrough", "--record", str(rec),
                                 "--broadcast", str(EVID / "walk-waiting.json"), "--broadcast", str(link)])
        self.assertEqual(code, 2, err)
        self.assertEqual(rec.read_bytes(), before)

    def test_the_block_number_bound_is_exactly_two_to_the_64(self):
        a, b = waiting_and_complete()
        a["receipts"][0]["blockNumber"] = hex(2 ** 64 - 1)
        self.assertEqual(evidence.walkthrough_entries([a, b], TOKEN, CHAIN)[0]["blockNumber"], 2 ** 64 - 1)
        a["receipts"][0]["blockNumber"] = hex(2 ** 64)
        with self.assertRaisesRegex(ValueError, "blockNumber is out of range"):
            evidence.walkthrough_entries([a, b], TOKEN, CHAIN)

    def test_the_input_file_is_closed_after_reading(self):
        closed = []
        real = os.close
        with mock.patch.object(cli.os, "close", side_effect=lambda fd: (closed.append(fd), real(fd))[1]):
            cli._read_input(str(EVID / "checks-waiting.log"), "--log")
        self.assertEqual(len(closed), 1)

    def test_a_read_error_after_opening_is_exit_2(self):
        _, rec = dev_repo(self.tmp)
        with mock.patch.object(cli.os, "fstat", side_effect=OSError(5, "Input/output error")):
            code, _, err = main(["record", "checks", "--record", str(rec), "--log", str(EVID / "checks-waiting.log")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_a_non_regular_file_is_named_as_such(self):
        _, rec = dev_repo(self.tmp)
        code, _, err = main(["record", "checks", "--record", str(rec), "--log", "/dev/null"])
        self.assertEqual(code, 2)
        self.assertIn("not a regular file", err)


class TestReadmeNote(unittest.TestCase):
    def test_the_readme_says_only_regular_files(self):
        text = (TOOL_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("only regular files", text)


if __name__ == "__main__":
    unittest.main()
