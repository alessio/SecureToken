"""Spec #83 (D1.3e): `record walkthrough --receipt FILE` and `walkthrough execute-after`.

The fixtures in fixtures/interrupted/ are real output of Foundry v1.9.0 on a local anvil chain (31337): a Walkthrough
broadcast killed with `kill -9` after its first transaction, then `--start-fresh`, in two flows (X: the transaction was
mined; Y: it was dropped from the pool and sent again). How they were made is in the Fixtures section of
tools/deploy/README.md. Every refusal below is asserted by its full message, so an earlier guard cannot satisfy a row."""
import copy
import datetime
import itertools
import json
import os
import subprocess
import sys
import unittest

from deploytool import cli, evidence

from tests.helpers import FIXTURES, SCRIPT, TOOL_DIR, TmpCase, write
from tests.test_evidence import (CHAIN, EVID, STEPS, TOKEN, broadcast_args, dev_repo, expected_from, main, pairs,
                                 run, run_with)

INT = FIXTURES / "interrupted"
FETCH = "has no receipt: fetch it with cast receipt {h} --json and pass it with --receipt"
STOP = "was never sent, and no later run sends it"


def irun(name):
    with open(INT / name, encoding="utf-8") as f:
        return json.load(f)


def x_runs():
    return [irun("x-interrupted.json"), irun("x-fresh.json"), irun("x-complete.json")]


def y_runs():
    return [irun("y-interrupted.json"), irun("y-fresh.json"), irun("y-complete.json")]


def x_receipt():
    return irun("x-receipt.json")


def ids_of(r):
    return r["returns"]["steps"]["value"].split(" ")


def restamped(r, stamp):
    out = copy.deepcopy(r)
    out["timestamp"] = stamp
    return out


def only(r, step):
    """A copy of run `r` holding only its transaction for `step` (and that transaction's receipt, if any)."""
    i = ids_of(r).index(step)
    out = copy.deepcopy(r)
    out["returns"]["steps"]["value"] = step
    out["transactions"] = [out["transactions"][i]]
    h = out["transactions"][0]["hash"]
    out["receipts"] = [x for x in out["receipts"] if x["transactionHash"] == h]
    return out


def head(r, last):
    """A copy of run `r` that ends at its step `last`, with the receipts of the transactions that are kept."""
    k = ids_of(r).index(last) + 1
    out = copy.deepcopy(r)
    out["returns"]["steps"]["value"] = " ".join(ids_of(r)[:k])
    out["transactions"] = out["transactions"][:k]
    kept = {t["hash"] for t in out["transactions"]}
    out["receipts"] = [x for x in out["receipts"] if x["transactionHash"] in kept]
    return out


def set_execute_after(r, value):
    """Set `executeAfter` in the RecoveryProposed event of run `r`'s `recovery-repropose` receipt, in place."""
    _, rc = pairs(r)["recovery-repropose"]
    for lg in rc["logs"]:
        if lg["topics"][0] == evidence._PROPOSED:
            lg["data"] = "0x" + format(value, "064x")


def left_out(n, step, h, m):
    return f"left out: run {n} {step} {h or 'not sent'} has no receipt; run {m} sent {step} again"


def x_expected_notes(order=(1, 2, 3)):
    """The notes of the X flow worked out from the raw files: every null transaction of x-interrupted."""
    xi = x_runs()[0]
    return [left_out(order[0], sid, None, order[1]) for sid, tx in zip(ids_of(xi), xi["transactions"])
            if tx["hash"] is None]


def x_expected_entries():
    xi, xf, xc = x_runs()
    rc = x_receipt()
    first = {"step": "holder-enroll", "txHash": xi["transactions"][0]["hash"], "blockNumber": int(rc["blockNumber"], 16)}
    return [first] + expected_from([xf, xc])


def t2x():
    """executeAfter of recovery-repropose in the X flow, read from the raw event."""
    xf = x_runs()[1]
    _, rc = pairs(xf)["recovery-repropose"]
    return int([lg["data"] for lg in rc["logs"] if lg["topics"][0] == evidence._PROPOSED][0], 16)


def with_(rc, **kw):
    out = copy.deepcopy(rc)
    for k, v in kw.items():
        if v is KeyError:
            del out[k]
        else:
            out[k] = v
    return out


class Snapshot:
    """Deep copies of the inputs of a call, to show they are not changed."""

    def __init__(self, case, *objs):
        self.case, self.objs, self.before = case, objs, copy.deepcopy(objs)

    def check(self):
        self.case.assertEqual(self.objs, self.before)


class FillCase(unittest.TestCase):
    def fill_fails(self, runs, receipts, message, token=TOKEN):
        snap = Snapshot(self, runs, receipts)
        with self.assertRaises(ValueError) as cm:
            evidence.fill_receipts(runs, receipts, token)
        self.assertEqual(str(cm.exception), message)
        snap.check()

    def entries_fail(self, runs, receipts, message):
        snap = Snapshot(self, runs, receipts)
        with self.assertRaises(ValueError) as cm:
            evidence.walkthrough_entries(runs, TOKEN, CHAIN, receipts)
        self.assertEqual(str(cm.exception), message)
        snap.check()


class TestXInterrupted(FillCase):
    def test_1_the_receipt_fills_the_gap_and_the_fresh_runs_carry_on(self):
        runs, rcs = x_runs(), [x_receipt()]
        snap = Snapshot(self, runs, rcs)
        got = evidence.walkthrough_entries(runs, TOKEN, CHAIN, rcs)
        self.assertEqual([e["step"] for e in got], STEPS)
        self.assertEqual(got, x_expected_entries())
        self.assertEqual(got[0]["txHash"], runs[0]["pending"][0])
        self.assertEqual(got[0]["blockNumber"], int(rcs[0]["blockNumber"], 16))
        self.assertIs(type(got[0]["blockNumber"]), int)
        snap.check()

    def test_1_the_notes_list_every_unsent_transaction_and_say_nothing_about_the_receipted_one(self):
        runs, rcs = x_runs(), [x_receipt()]
        snap = Snapshot(self, runs, rcs)
        notes = evidence.walkthrough_notes(runs, TOKEN, CHAIN, rcs)
        self.assertEqual(notes, x_expected_notes())
        self.assertEqual(len(notes), 11)
        self.assertFalse([n for n in notes if "holder-enroll" in n])
        self.assertTrue(all("not sent" in n for n in notes))
        snap.check()

    def test_1_fill_receipts_returns_new_runs_with_the_receipt_added_and_the_unsent_ones_removed(self):
        runs, rcs = x_runs(), [x_receipt()]
        snap = Snapshot(self, runs, rcs)
        out, notes = evidence.fill_receipts(runs, rcs, TOKEN)
        self.assertIsInstance(out, list)
        self.assertEqual(notes, x_expected_notes())
        self.assertEqual(len(out), 3)
        first = out[0]
        self.assertEqual(ids_of(first), ["holder-enroll"])
        self.assertEqual(len(first["transactions"]), 1)
        self.assertEqual(first["transactions"][0], runs[0]["transactions"][0])
        self.assertEqual(first["receipts"], [x_receipt()])
        self.assertEqual(out[1], runs[1])
        self.assertEqual(out[2], runs[2])
        for a, b in zip(out, runs):
            self.assertIsNot(a, b)
        out[1]["receipts"].clear()  # the result shares nothing with the inputs
        snap.check()

    def test_1_with_no_receipts_and_complete_runs_the_result_is_the_same_as_before(self):
        runs = [run("walk-waiting.json"), run("walk-complete.json")]
        out, notes = evidence.fill_receipts(runs, [], TOKEN)
        self.assertEqual((out, notes), (runs, []))
        self.assertEqual(evidence.walkthrough_entries(runs, TOKEN, CHAIN, ()), expected_from(runs))
        self.assertEqual(evidence.walkthrough_entries(runs, TOKEN, CHAIN), expected_from(runs))
        self.assertEqual(evidence.walkthrough_notes(runs, TOKEN, CHAIN), [])

    def test_2_without_the_receipt_the_run_is_refused_naming_the_step_the_hash_and_cast_receipt(self):
        runs = x_runs()
        h = runs[0]["pending"][0]
        self.entries_fail(runs, [], f"run 1: holder-enroll {h} " + FETCH.format(h=h))
        with self.assertRaises(ValueError) as cm:
            evidence.walkthrough_notes(runs, TOKEN, CHAIN)
        self.assertEqual(str(cm.exception), f"run 1: holder-enroll {h} " + FETCH.format(h=h))
        with self.assertRaises(ValueError):
            evidence.recovery_execute_after(runs, TOKEN, CHAIN)

    def test_8_the_runs_in_any_input_order_give_the_same_entries_and_the_notes_in_timestamp_order(self):
        base, rcs = x_runs(), [x_receipt()]
        for perm in itertools.permutations(range(3)):
            with self.subTest(perm=perm):
                runs = [copy.deepcopy(base[i]) for i in perm]
                self.assertEqual(evidence.walkthrough_entries(runs, TOKEN, CHAIN, rcs), x_expected_entries())
                n, m = perm.index(0) + 1, perm.index(1) + 1  # 1-based positions in the input order
                self.assertEqual(evidence.walkthrough_notes(runs, TOKEN, CHAIN, rcs), x_expected_notes((n, m)))
                out, _ = evidence.fill_receipts(runs, rcs, TOKEN)
                self.assertEqual([r["timestamp"] for r in out], sorted(r["timestamp"] for r in base))


class TestYDropped(FillCase):
    def test_3_a_dropped_transaction_sent_again_is_left_out_with_a_note(self):
        runs = y_runs()
        snap = Snapshot(self, runs)
        h = runs[0]["pending"][0]
        self.assertEqual(h, runs[1]["transactions"][0]["hash"])  # the same transaction in both runs
        got = evidence.walkthrough_entries(runs, TOKEN, CHAIN)
        self.assertEqual(len(got), 11)
        self.assertEqual(got, expected_from(runs[1:]))
        self.assertEqual(got[0], {"step": "holder-enroll", "txHash": h,
                                  "blockNumber": int(runs[1]["receipts"][0]["blockNumber"], 16)})
        notes = evidence.walkthrough_notes(runs, TOKEN, CHAIN)
        want = [left_out(1, sid, tx["hash"], 2) for sid, tx in zip(ids_of(runs[0]), runs[0]["transactions"])]
        self.assertEqual(len(want), 12)
        self.assertEqual(want[0], f"left out: run 1 holder-enroll {h} has no receipt; run 2 sent holder-enroll again")
        self.assertEqual(notes, want + ["dropped: run 1 has no transaction left"])
        snap.check()

    def test_3_the_dropped_run_is_not_in_the_result_and_the_run_numbers_stay_the_input_positions(self):
        runs = y_runs()
        out, notes = evidence.fill_receipts(runs, [], TOKEN)
        self.assertEqual(out, runs[1:])
        runs[2]["receipts"][0]["status"] = "0x0"
        self.entries_fail(runs, [], "run 3: recovery-execute: receipt status is '0x0', not 0x1")

    def test_f16_later_errors_name_input_positions_when_the_input_is_not_in_timestamp_order(self):
        yi, yf, yc = y_runs()
        yc["receipts"][0]["status"] = "0x0"
        self.entries_fail([yc, yi, yf], [], "run 1: recovery-execute: receipt status is '0x0', not 0x1")

    def test_f15_the_receipt_goes_to_the_latest_run_by_timestamp_in_any_input_order(self):
        yi, yf, _ = y_runs()
        rc = copy.deepcopy(yf["receipts"][0])
        h = rc["transactionHash"]
        yf["receipts"] = yf["receipts"][1:]
        later = only(yf, "holder-enroll")
        later["timestamp"] = yf["timestamp"] + 1
        later["transactions"][0]["hash"] = "0x" + "ab" * 32
        later["receipts"] = [{**rc, "transactionHash": "0x" + "ab" * 32}]
        for runs in ([yi, yf, later], [yf, yi, later], [later, yf, yi]):
            with self.subTest(order=[r["timestamp"] for r in runs]):
                out, notes = evidence.fill_receipts(runs, [rc], TOKEN)
                self.assertEqual([r["timestamp"] for r in out], [yf["timestamp"], later["timestamp"]])
                self.assertEqual(ids_of(out[0]), ids_of(yf))
                self.assertEqual(out[0]["receipts"], [*yf["receipts"], rc])
                self.assertIn(left_out(runs.index(yi) + 1, "holder-enroll", h, runs.index(yf) + 1), notes)
                self.assertEqual(notes[-1], f"dropped: run {runs.index(yi) + 1} has no transaction left")

    def test_f12_the_note_names_the_earliest_later_run_that_sent_the_step(self):
        xi, xf, xc = x_runs()
        again = only(xf, "holder-to-alice")
        again["timestamp"] = xc["timestamp"] + 1
        _, notes = evidence.fill_receipts([xi, xf, xc, again], [x_receipt()], TOKEN)
        self.assertIn(left_out(1, "holder-to-alice", None, 2), notes)

    def test_r8_the_result_shares_no_receipt_with_the_inputs(self):
        runs, rcs = x_runs(), [x_receipt()]
        snap = Snapshot(self, runs, rcs)
        out, _ = evidence.fill_receipts(runs, rcs, TOKEN)
        out[0]["receipts"][0]["status"] = "0x0"
        snap.check()

    def test_3_a_receipt_for_the_hash_that_the_fresh_run_already_receipted_is_refused(self):
        runs = y_runs()
        rc = copy.deepcopy(runs[1]["receipts"][0])
        h = rc["transactionHash"]
        self.assertEqual(h, runs[0]["pending"][0])
        self.entries_fail(runs, [rc], f"receipt 1 ({h}): run 2 already has a receipt; a receipt is never replaced")

    def test_5_the_receipt_goes_to_the_latest_run_that_holds_the_hash(self):
        yi, yf, yc = y_runs()
        rc = copy.deepcopy(yf["receipts"][0])
        h = rc["transactionHash"]
        yf["receipts"] = yf["receipts"][1:]  # no run holds a receipt for h now
        later = only(yf, "holder-enroll")
        later["timestamp"] = yf["timestamp"] + 1
        other = "0x" + "ab" * 32
        later["transactions"][0]["hash"] = other
        later["receipts"] = [{**rc, "transactionHash": other}]
        runs = [yi, yf, later]
        snap = Snapshot(self, runs, [rc])
        out, notes = evidence.fill_receipts(runs, [rc], TOKEN)
        self.assertEqual(len(out), 2)
        self.assertEqual(ids_of(out[0]), ids_of(yf))
        self.assertEqual(out[0]["receipts"], [*yf["receipts"], rc])
        self.assertEqual(out[1], later)
        self.assertIn(left_out(1, "holder-enroll", h, 2), notes)
        self.assertEqual(len([n for n in notes if n.startswith("left out: run 1 ")]), 12)
        self.assertEqual(notes[-1], "dropped: run 1 has no transaction left")
        snap.check()


class TestDoubleInterruption(FillCase):
    """The same signed transaction pending in two killed runs, mined once: every run is passed (#83 decision a)."""

    def runs(self):
        yi, yf, yc = y_runs()
        rc = copy.deepcopy(yf["receipts"][0])
        run2 = restamped(yi, yi["timestamp"] + 1000)
        run3 = copy.deepcopy(yf)
        run3["returns"]["steps"]["value"] = " ".join(ids_of(yf)[1:])
        run3["transactions"], run3["receipts"] = yf["transactions"][1:], yf["receipts"][1:]
        return {"yi": yi, "run2": run2, "run3": run3, "yc": yc}, rc

    def expected_notes(self, pos):
        h = y_runs()[0]["pending"][0]
        yi = y_runs()[0]
        first = [left_out(pos["yi"], sid, tx["hash"], pos["run2"] if sid == "holder-enroll" else pos["run3"])
                 for sid, tx in zip(ids_of(yi), yi["transactions"])]
        second = [left_out(pos["run2"], sid, None, pos["run3"]) for sid in ids_of(yi)[1:]]
        self.assertEqual(first[0], left_out(pos["yi"], "holder-enroll", h, pos["run2"]))
        return first + [f"dropped: run {pos['yi']} has no transaction left"] + second

    def expected_entries(self, rc):
        _, yf, yc = y_runs()
        first = {"step": "holder-enroll", "txHash": rc["transactionHash"], "blockNumber": int(rc["blockNumber"], 16)}
        return [first] + expected_from([yf, yc])[1:]

    def test_the_receipt_goes_to_the_latest_holder_and_all_four_runs_record(self):
        named, rc = self.runs()
        order = ["yi", "run2", "run3", "yc"]
        runs = [named[k] for k in order]
        snap = Snapshot(self, runs, [rc])
        got = evidence.walkthrough_entries(runs, TOKEN, CHAIN, [rc])
        self.assertEqual(len(got), 11)
        self.assertEqual(got, self.expected_entries(rc))
        self.assertEqual(evidence.walkthrough_notes(runs, TOKEN, CHAIN, [rc]),
                         self.expected_notes({k: i + 1 for i, k in enumerate(order)}))
        snap.check()

    def test_any_input_order_gives_the_same_entries_and_the_notes_in_timestamp_order(self):
        named, rc = self.runs()
        for order in (["yc", "run3", "run2", "yi"], ["run2", "yc", "yi", "run3"], ["run3", "yi", "yc", "run2"]):
            with self.subTest(order=order):
                runs = [copy.deepcopy(named[k]) for k in order]
                self.assertEqual(evidence.walkthrough_entries(runs, TOKEN, CHAIN, [rc]), self.expected_entries(rc))
                self.assertEqual(evidence.walkthrough_notes(runs, TOKEN, CHAIN, [rc]),
                                 self.expected_notes({k: i + 1 for i, k in enumerate(order)}))

    def test_without_the_receipt_the_latest_copy_is_refused(self):
        named, rc = self.runs()
        h = rc["transactionHash"]
        runs = [named[k] for k in ("yi", "run2", "run3", "yc")]
        self.entries_fail(runs, [], f"run 2: holder-enroll {h} " + FETCH.format(h=h))


class TestReceiptRefusals(FillCase):
    def setUp(self):
        self.runs = x_runs()
        self.h = self.runs[0]["pending"][0]
        self.rc = x_receipt()

    def refuse(self, rc, message, runs=None):
        self.fill_fails(self.runs if runs is None else runs, [rc], message)

    def test_4_a_failed_receipt_names_its_hash_and_status(self):
        self.refuse(with_(self.rc, status="0x0"), f"receipt 1 ({self.h}): status is '0x0', not 0x1")
        self.refuse(with_(self.rc, status=1), f"receipt 1 ({self.h}): status is 1, not 0x1")
        self.refuse(with_(self.rc, status=KeyError), f"receipt 1 ({self.h}): status is None, not 0x1")

    def test_4_to_another_address_is_refused(self):
        other = "0x" + "11" * 20
        tx_to = self.runs[0]["transactions"][0]["transaction"]["to"]
        self.refuse(with_(self.rc, to=other), f"receipt 1 ({self.h}): to {other} is not the transaction's to {tx_to}")

    def test_4_to_is_compared_ignoring_case(self):
        rc = with_(self.rc, to=self.rc["to"].upper().replace("0X", "0x"))
        out, _ = evidence.fill_receipts(self.runs, [rc], TOKEN)
        self.assertEqual(out[0]["receipts"], [rc])

    def test_4_from_another_address_is_refused(self):
        other = "0x" + "22" * 20
        tx_from = self.runs[0]["transactions"][0]["transaction"]["from"]
        self.refuse(with_(self.rc, **{"from": other}),
                    f"receipt 1 ({self.h}): from {other} is not the transaction's from {tx_from}")

    def test_4_from_is_optional_and_compared_ignoring_case(self):
        out, _ = evidence.fill_receipts(self.runs, [with_(self.rc, **{"from": KeyError})], TOKEN)
        self.assertEqual(len(out[0]["receipts"]), 1)
        rc = with_(self.rc, **{"from": self.rc["from"].upper().replace("0X", "0x")})
        out, _ = evidence.fill_receipts(self.runs, [rc], TOKEN)
        self.assertEqual(out[0]["receipts"], [rc])

    def test_4_a_malformed_from_is_refused(self):
        self.refuse(with_(self.rc, **{"from": "0x12"}),
                    f"receipt 1 ({self.h}): from is not a 0x address of 40 hex digits")
        self.refuse(with_(self.rc, **{"from": None}),
                    f"receipt 1 ({self.h}): from is not a 0x address of 40 hex digits")

    def test_4_a_missing_or_malformed_to_is_refused(self):
        for bad in (KeyError, None, "0x12", 5):
            with self.subTest(to=bad):
                self.refuse(with_(self.rc, to=bad), f"receipt 1 ({self.h}): to is not a 0x address of 40 hex digits")

    def test_4_a_hash_in_no_run_is_refused(self):
        other = "0x" + "cd" * 32
        self.refuse(with_(self.rc, transactionHash=other), f"receipt 1 ({other}): not in any given run")

    def test_4_a_hash_whose_transaction_already_has_a_receipt_is_refused(self):
        wait = [run("walk-waiting.json"), run("walk-complete.json")]
        rc = copy.deepcopy(wait[0]["receipts"][0])
        h = rc["transactionHash"]
        self.fill_fails(wait, [rc], f"receipt 1 ({h}): run 1 already has a receipt; a receipt is never replaced")

    def test_4_a_receipt_held_by_a_later_run_counts_too(self):
        wait = [run("walk-waiting.json"), run("walk-complete.json")]
        rc = copy.deepcopy(wait[1]["receipts"][0])
        h = rc["transactionHash"]
        self.fill_fails(wait, [rc], f"receipt 1 ({h}): run 2 already has a receipt; a receipt is never replaced")

    def test_4_the_same_hash_in_two_receipts_is_refused(self):
        self.fill_fails(self.runs, [self.rc, copy.deepcopy(self.rc)],
                        f"receipt 2 ({self.h}): the same transaction hash as receipt 1")

    def test_4_not_an_object_is_refused(self):
        for bad in ([], "0x", 7, None, [self.rc]):
            with self.subTest(bad=bad):
                self.refuse(bad, "receipt 1: not a JSON object")

    def test_4_a_missing_or_malformed_transaction_hash_is_refused(self):
        msg = "receipt 1: transactionHash must be 0x plus 64 lower-case hex digits"
        for bad in (KeyError, None, 5, self.h.upper().replace("0X", "0x"), self.h[:-1], self.h + "0", self.h[2:],
                    self.h + "\n"):
            with self.subTest(h=bad):
                self.refuse(with_(self.rc, transactionHash=bad), msg)

    def test_4_logs_that_are_not_a_list_are_refused(self):
        for bad in (KeyError, None, {}, "0x"):
            with self.subTest(logs=bad):
                self.refuse(with_(self.rc, logs=bad), f"receipt 1 ({self.h}): logs must be a list")

    def test_4_a_missing_or_malformed_block_number_is_refused(self):
        for bad in (KeyError, None, 2, "2", "0x", "not hex", "0x2\n"):
            with self.subTest(block=bad):
                self.refuse(with_(self.rc, blockNumber=bad),
                            f"receipt 1 ({self.h}): blockNumber is not a 0x hex number: "
                            f"{None if bad is KeyError else bad!r}")

    def test_4_a_block_number_out_of_range_is_refused(self):
        self.refuse(with_(self.rc, blockNumber=hex(2 ** 64)), f"receipt 1 ({self.h}): blockNumber is out of range")
        out, _ = evidence.fill_receipts(self.runs, [with_(self.rc, blockNumber=hex(2 ** 64 - 1))], TOKEN)
        self.assertEqual(len(out[0]["receipts"]), 1)

    def test_4_the_shape_comes_before_the_match_and_the_duplicates_come_before_the_match(self):
        unknown = with_(self.rc, transactionHash="0x" + "cd" * 32)
        self.fill_fails(self.runs, [unknown, with_(self.rc, logs=None)], f"receipt 2 ({self.h}): logs must be a list")
        self.fill_fails(self.runs, [unknown, copy.deepcopy(unknown)],
                        f"receipt 2 ({unknown['transactionHash']}): the same transaction hash as receipt 1")
        self.fill_fails(self.runs, [unknown, with_(self.rc, status="0x0")], f"receipt 2 ({self.h}): status is '0x0', not 0x1")

    def test_4_the_receipts_must_be_a_list_of_receipts(self):
        for bad in (None, {}, "x", 3):
            with self.subTest(bad=bad), self.assertRaises(ValueError) as cm:
                evidence.fill_receipts(self.runs, bad, TOKEN)
            self.assertEqual(str(cm.exception), "receipts must be a list of receipt objects")

    def test_4_a_bad_token_is_refused(self):
        with self.assertRaises(ValueError) as cm:
            evidence.fill_receipts(self.runs, [self.rc], "0x1234")
        self.assertIn("token", str(cm.exception))

    def test_4_no_runs_and_not_a_run_are_refused_as_before(self):
        for bad, msg in (([], "no runs given: want at least one Walkthrough run file"),
                         ("x", "no runs given: want at least one Walkthrough run file"),
                         ([[]], "run 1: not a JSON object")):
            with self.subTest(bad=bad), self.assertRaises(ValueError) as cm:
                evidence.fill_receipts(bad, [], TOKEN)
            self.assertEqual(str(cm.exception), msg)

    def test_4_the_shape_errors_of_a_run_are_reported_first_with_the_old_wording(self):
        base = x_runs()

        def shape(mutate, msg):
            runs = copy.deepcopy(base)
            mutate(runs[1])
            self.fill_fails(runs, [self.rc], msg)

        shape(lambda r: r.pop("timestamp"), "run 2: timestamp is missing or not an integer")
        shape(lambda r: r.update(timestamp=True), "run 2: timestamp is missing or not an integer")
        shape(lambda r: r.update(timestamp="5"), "run 2: timestamp is missing or not an integer")
        shape(lambda r: r.pop("returns"), "run 2: returns.steps.value is missing (is this a Walkthrough run file?)")
        shape(lambda r: r["returns"]["steps"].update(value=""), "run 2: returns.steps.value is empty: the run sent nothing")
        shape(lambda r: r.update(transactions="x"), "run 2: transactions and receipts must be lists")
        shape(lambda r: r.update(receipts=None), "run 2: transactions and receipts must be lists")
        shape(lambda r: r["returns"]["steps"].update(value=r["returns"]["steps"]["value"] + " recovery-execute"),
              "run 2: 12 step ids but 11 transactions")
        shape(lambda r: r["transactions"].pop(), "run 2: 11 step ids but 10 transactions")
        shape(lambda r: r["transactions"].__setitem__(0, 5), "run 2: holder-to-alice: the transaction is not an object")
        shape(lambda r: r["transactions"][0].update(hash="0xABC"),
              "run 2: holder-to-alice: transaction hash must be 0x plus 64 lower-case hex digits")
        shape(lambda r: r["transactions"][0].update(hash=5),
              "run 2: holder-to-alice: transaction hash must be 0x plus 64 lower-case hex digits")

    def test_4_two_runs_with_the_same_timestamp_are_refused(self):
        runs = x_runs()
        runs[1]["timestamp"] = runs[0]["timestamp"]
        self.fill_fails(runs, [self.rc], "two runs have the same timestamp: their order is unknown (run-latest.json is "
                        "a copy of the newest run-<ms>.json: pass one of the two, not both)")


class TestNeverMined(FillCase):
    def test_5_the_interrupted_run_alone_is_refused_at_the_first_step_nobody_sent_again(self):
        runs = x_runs()[:1]
        self.entries_fail(runs, [x_receipt()], f"run 1: holder-to-alice {STOP}")
        self.fill_fails(runs, [x_receipt()], f"run 1: holder-to-alice {STOP}")

    def test_5_the_last_transaction_of_the_fresh_run_without_its_receipt_is_refused(self):
        xi, xf, _ = x_runs()
        h = xf["transactions"][-1]["hash"]
        xf["receipts"] = [x for x in xf["receipts"] if x["transactionHash"] != h]
        self.assertEqual(ids_of(xf)[-1], "recovery-repropose")
        self.entries_fail([xi, xf], [x_receipt()], f"run 2: recovery-repropose {h} " + FETCH.format(h=h))

    def test_5_a_later_run_that_never_sent_the_step_does_not_count(self):
        xi, xf, _ = x_runs()
        h = xf["transactions"][-1]["hash"]
        xf["receipts"] = [x for x in xf["receipts"] if x["transactionHash"] != h]
        unsent = only(xi, "recovery-repropose")
        unsent["timestamp"] = xf["timestamp"] + 1
        self.assertIsNone(unsent["transactions"][0]["hash"])
        self.entries_fail([xi, xf, unsent], [x_receipt()], f"run 2: recovery-repropose {h} " + FETCH.format(h=h))

    def test_5_an_earlier_run_that_sent_the_step_does_not_count(self):
        xi, xf, xc = x_runs()
        xi["timestamp"] = xc["timestamp"] + 1  # the interrupted run is now the newest
        self.entries_fail([xi, xf, xc], [x_receipt()], f"run 1: holder-to-alice {STOP}")

    def test_5_a_later_run_that_sent_the_step_but_has_no_receipt_either_is_refused_at_that_run(self):
        xi, xf, xc = x_runs()
        again = only(xf, "holder-to-alice")
        again["timestamp"] = xc["timestamp"] + 1
        again["receipts"] = []
        h = again["transactions"][0]["hash"]
        self.entries_fail([xi, xf, xc, again], [x_receipt()],
                          f"run 4: holder-to-alice {h} " + FETCH.format(h=h))

    def test_5_a_transaction_that_was_sent_but_whose_hash_no_receipt_carries_is_not_receipted(self):
        xi, xf, _ = x_runs()
        h = xf["transactions"][3]["hash"]
        xf["receipts"][3]["transactionHash"] = "0x" + "ef" * 32  # a receipt for another transaction
        self.entries_fail([xi, xf], [x_receipt()], f"run 2: alice-to-clare {h} " + FETCH.format(h=h))


class TestRepeatedStep(FillCase):
    def test_6_a_receipt_for_a_step_that_a_later_run_sends_again_is_refused_as_a_repeated_step(self):
        xi, xf, xc = x_runs()
        yf = y_runs()[1]
        again = only(yf, "holder-enroll")
        again["timestamp"] = xc["timestamp"] + 1
        self.assertNotEqual(again["transactions"][0]["hash"], xi["pending"][0])
        self.entries_fail([xi, xf, xc, again], [x_receipt()], "step holder-enroll is repeated (second time at position 12)")


class TestExecuteAfterFromAFilledReceipt(FillCase):
    def waiting_without_repropose(self):
        a = run("walk-waiting.json")
        i = ids_of(a).index("recovery-repropose")
        rc = a["receipts"].pop(i)
        self.assertEqual(rc["transactionHash"], a["transactions"][i]["hash"])
        return a, rc

    def test_7_the_value_equals_the_one_from_the_untouched_file(self):
        a, rc = self.waiting_without_repropose()
        want = evidence.recovery_execute_after([run("walk-waiting.json")], TOKEN, CHAIN)
        self.assertEqual(list(want), ["recovery-propose", "recovery-repropose"])
        snap = Snapshot(self, [a], [rc])
        got = evidence.recovery_execute_after([a], TOKEN, CHAIN, [rc])
        self.assertEqual(got, want)
        snap.check()

    def test_7_without_the_receipt_it_is_refused_naming_the_step(self):
        a, rc = self.waiting_without_repropose()
        h = rc["transactionHash"]
        self.entries_fail([a], [], f"run 1: recovery-repropose {h} " + FETCH.format(h=h))
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_execute_after([a], TOKEN, CHAIN)
        self.assertEqual(str(cm.exception), f"run 1: recovery-repropose {h} " + FETCH.format(h=h))

    def test_7_a_filled_receipt_without_the_proposal_event_is_still_refused(self):
        a, rc = self.waiting_without_repropose()
        rc["logs"] = []
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_execute_after([a], TOKEN, CHAIN, [rc])
        self.assertEqual(str(cm.exception), "recovery-repropose: the receipt holds 0 RecoveryProposed events from the "
                                            "token, want exactly 1")

    def test_7_a_filled_receipt_for_a_step_with_the_wrong_function_is_still_refused(self):
        a, rc = self.waiting_without_repropose()
        i = ids_of(a).index("recovery-repropose")
        a["transactions"][i]["function"] = "cancelRecovery(address)"
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_execute_after([a], TOKEN, CHAIN, [rc])
        self.assertEqual(str(cm.exception), "run 1: recovery-repropose: function is 'cancelRecovery(address)', want "
                                            "proposeRecovery(address,address)")

    def test_7_an_execute_after_of_2_pow_64_or_more_is_refused(self):
        a = run("walk-waiting.json")
        set_execute_after(a, 2 ** 64)
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_execute_after([a], TOKEN, CHAIN)
        self.assertEqual(str(cm.exception), "recovery-repropose: executeAfter is out of range")

    def test_7_the_x_flow_gives_both_values_too(self):
        got = evidence.recovery_execute_after(x_runs(), TOKEN, CHAIN, [x_receipt()])
        xf = x_runs()[1]
        topic = evidence._PROPOSED
        for step in got:
            data = [lg["data"] for lg in pairs(xf)[step][1]["logs"] if lg["topics"][0] == topic]
            self.assertEqual(got[step], int(data[0], 16))
        self.assertEqual(list(got), ["recovery-propose", "recovery-repropose"])
        with self.assertRaises(ValueError):
            evidence.recovery_execute_after(x_runs(), TOKEN, CHAIN)


class TestCli(TmpCase):
    def record_args(self, runs, receipts=(), extra=()):
        _, rec = dev_repo(self.tmp)
        out = []
        for i, r in enumerate(runs):
            out += ["--broadcast", str(write(self.tmp / f"in-{i}.json", json.dumps(r)))]
        for i, r in enumerate(receipts):
            out += ["--receipt", str(write(self.tmp / f"rc-{i}.json", json.dumps(r)))]
        return rec, ["record", "walkthrough", "--record", str(rec), *out, *extra]

    def int_args(self, *names):
        return [x for n in names for x in ("--broadcast", str(INT / n))]

    def test_10_a_refusal_after_left_out_notes_prints_no_note(self):
        """#106: these runs have notes and stop early, so printing them before the checks would fail here."""
        runs = y_runs()[:2]
        rec, args = self.record_args(runs)
        self.assertNotEqual(evidence.walkthrough_notes(runs, TOKEN, CHAIN), [])
        before = rec.read_bytes()
        self.assertEqual(main(args), (2, "", "error: step recovery-execute is missing: the runs end after "
                                             "recovery-repropose\n"))
        self.assertEqual(rec.read_bytes(), before)

    def test_10_x_writes_the_record_and_prints_the_notes_before_the_existing_lines(self):
        _, rec = dev_repo(self.tmp)
        code, out, err = main(["record", "walkthrough", "--record", str(rec),
                               *self.int_args("x-interrupted.json", "x-fresh.json", "x-complete.json"),
                               "--receipt", str(INT / "x-receipt.json")])
        self.assertEqual((code, err), (0, ""), out)
        lines = out.splitlines()
        self.assertEqual(lines[:11], x_expected_notes())
        self.assertEqual(lines[11], "walkthrough: 11 steps from 3 run file(s)")
        after = evidence.recovery_execute_after(x_runs(), TOKEN, CHAIN, [x_receipt()])
        self.assertEqual(lines[12:], [f"{s} executeAfter {t} (from the RecoveryProposed event in its receipt)"
                                      for s, t in after.items()])
        self.assertEqual(len(lines), 14)
        written = json.loads(rec.read_text(encoding="utf-8"))
        self.assertEqual(written["walkthrough"], x_expected_entries())
        self.assertEqual(rec.read_text(encoding="utf-8"), json.dumps(written, indent=2) + "\n")

    def test_10_the_written_record_passes_the_record_checks(self):
        from deploytool.record import record_problems
        repo, rec = dev_repo(self.tmp)
        code, _, err = main(["record", "walkthrough", "--record", str(rec),
                             *self.int_args("x-interrupted.json", "x-fresh.json", "x-complete.json"),
                             "--receipt", str(INT / "x-receipt.json")])
        self.assertEqual((code, err), (0, ""))
        written = json.loads(rec.read_text(encoding="utf-8"))
        from tests.test_evidence import DEV
        self.assertEqual(record_problems(written, path="deployments/devnet/TwoFactorToken.json", repo_root=str(repo),
                                         networks=DEV), [])

    def test_10_y_needs_no_receipt_and_prints_its_notes(self):
        _, rec = dev_repo(self.tmp)
        code, out, err = main(["record", "walkthrough", "--record", str(rec),
                               *self.int_args("y-interrupted.json", "y-fresh.json", "y-complete.json")])
        self.assertEqual((code, err), (0, ""), out)
        lines = out.splitlines()
        self.assertEqual(len(lines), 12 + 1 + 1 + 2)
        self.assertEqual(lines[12], "dropped: run 1 has no transaction left")
        self.assertEqual(lines[13], "walkthrough: 11 steps from 3 run file(s)")
        self.assertEqual(json.loads(rec.read_text(encoding="utf-8"))["walkthrough"], expected_from(y_runs()[1:]))

    def test_10_the_receipt_option_is_repeatable_and_optional(self):
        # with no --receipt and complete runs the output has no notes and the record is the same as before
        _, rec = dev_repo(self.tmp)
        code, out, err = main(["record", "walkthrough", "--record", str(rec),
                               *broadcast_args("walk-waiting.json", "walk-complete.json")])
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        self.assertEqual(lines[0], "walkthrough: 11 steps from 2 run file(s)")
        self.assertEqual(len(lines), 3)
        # two receipts: the first fills the gap, a second for the same hash is refused
        rec2, args = self.record_args(x_runs(), [x_receipt(), x_receipt()])
        before = rec2.read_bytes()
        code, out, err = main(args)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(f"receipt 2 ({x_receipt()['transactionHash']}): the same transaction hash as receipt 1", err)
        self.assertEqual(rec2.read_bytes(), before)

    def test_10_a_bad_receipt_is_2_and_the_record_is_unchanged(self):
        bad = {"status 0x0": with_(x_receipt(), status="0x0"), "to": with_(x_receipt(), to="0x" + "11" * 20),
               "no hash": with_(x_receipt(), transactionHash=KeyError), "not an object": [x_receipt()]}
        for name, rc in bad.items():
            with self.subTest(name):
                self.setUp()
                rec, args = self.record_args(x_runs(), [rc])
                before = rec.read_bytes()
                code, out, err = main(args)
                self.assertEqual((code, out), (2, ""), err)
                self.assertTrue(err.startswith("error: receipt 1"), err)
                self.assertEqual(rec.read_bytes(), before)
                self.assertEqual(sorted(p.name for p in rec.parent.iterdir()), ["TwoFactorToken.json"])

    def test_10_without_the_receipt_the_interrupted_run_is_2_and_the_record_is_unchanged(self):
        rec, args = self.record_args(x_runs())
        before = rec.read_bytes()
        h = x_runs()[0]["pending"][0]
        code, out, err = main(args)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, f"error: run 1: holder-enroll {h} " + FETCH.format(h=h) + "\n")
        self.assertEqual(rec.read_bytes(), before)

    def test_10_a_receipt_that_is_not_json_or_missing_is_2(self):
        rec, args = self.record_args(x_runs(), [x_receipt()])
        before = rec.read_bytes()
        junk = write(self.tmp / "junk.json", "{nope")
        for path, word in ((junk, "is not valid UTF-8 JSON"), (self.tmp / "nope.json", "cannot read --receipt")):
            with self.subTest(path=path.name):
                a = args[:-1] + [str(path)]
                code, out, err = main(a)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(word, err)
                self.assertIn("--receipt", err)
                self.assertEqual(rec.read_bytes(), before)

    def test_10_a_receipt_that_is_a_symlink_a_fifo_or_a_directory_is_2(self):
        rec, args = self.record_args(x_runs(), [x_receipt()])
        before = rec.read_bytes()
        real = self.tmp / "rc-0.json"
        link = self.tmp / "link.json"
        link.symlink_to(real)
        fifo = self.tmp / "fifo.json"
        os.mkfifo(fifo)
        cases = {"symlink": (link, "is a symlink; symlinks are not followed"),
                 "fifo": (fifo, "is not a regular file"),
                 "directory": (self.tmp, "is not a regular file")}
        for name, (path, word) in cases.items():
            with self.subTest(name):
                code, out, err = main(args[:-1] + [str(path)])
                self.assertEqual((code, out), (2, ""))
                self.assertIn("--receipt", err)
                self.assertIn(word, err)
                self.assertEqual(rec.read_bytes(), before)

    def test_10_a_receipt_over_the_size_limit_is_2(self):
        rec, args = self.record_args(x_runs(), [x_receipt()])
        before = rec.read_bytes()
        big = write(self.tmp / "big.json", " " * (cli.MAX_INPUT_BYTES + 1))
        code, out, err = main(args[:-1] + [str(big)])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("is larger than", err)
        self.assertEqual(rec.read_bytes(), before)

    def test_10_the_existing_option_set_is_unchanged(self):
        import io
        import contextlib
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as o:
            cli.main(["record", "walkthrough", "--help"])
        text = o.getvalue()
        for opt in ("--record", "--broadcast", "--receipt", "--replace"):
            self.assertIn(opt, text)

    # ---- walkthrough execute-after ----

    def exec_args(self, *names, receipts=(), token=TOKEN, chain=CHAIN):
        out = ["walkthrough", "execute-after", "--token", token, "--chain-id", str(chain)]
        out += [x for n in names for x in ("--broadcast", str(n))]
        out += [x for n in receipts for x in ("--receipt", str(n))]
        return out

    @staticmethod
    def utc(t):
        return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def event_value(self, r, step):
        _, rc = pairs(r)[step]
        topic = evidence._PROPOSED
        data = [lg["data"] for lg in rc["logs"] if lg["topics"][0] == topic]
        self.assertEqual(len(data), 1)
        return int(data[0], 16)

    def test_11_walk_waiting_prints_both_proposals_and_the_wait(self):
        a = run("walk-waiting.json")
        t1, t2 = self.event_value(a, "recovery-propose"), self.event_value(a, "recovery-repropose")
        self.assertLess(t1, t2)
        code, out, err = main(self.exec_args(EVID / "walk-waiting.json"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), [f"recovery-propose executeAfter {t1} ({self.utc(t1)})",
                                            f"recovery-repropose executeAfter {t2} ({self.utc(t2)})",
                                            f"wait until {t2} ({self.utc(t2)})"])
        self.assertTrue(out.endswith("\n"))

    def test_11_x_with_the_receipt_prints_the_notes_first(self):
        xf = x_runs()[1]
        t1, t2 = self.event_value(xf, "recovery-propose"), self.event_value(xf, "recovery-repropose")
        code, out, err = main(self.exec_args(INT / "x-interrupted.json", INT / "x-fresh.json",
                                             receipts=[INT / "x-receipt.json"]))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), x_expected_notes() + [
            f"recovery-propose executeAfter {t1} ({self.utc(t1)})",
            f"recovery-repropose executeAfter {t2} ({self.utc(t2)})", f"wait until {t2} ({self.utc(t2)})"])

    def test_11_a_run_that_stops_after_the_first_proposal_waits_for_that_one(self):
        a = run("walk-waiting.json")
        ids = ids_of(a)[:ids_of(a).index("recovery-veto")]
        trimmed = run_with(a, ids, [pairs(a)[s] for s in ids])
        t1 = self.event_value(a, "recovery-propose")
        path = write(self.tmp / "t.json", json.dumps(trimmed))
        code, out, err = main(self.exec_args(path))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), [f"recovery-propose executeAfter {t1} ({self.utc(t1)})",
                                            f"wait until {t1} ({self.utc(t1)})"])

    def test_11_no_proposal_in_the_runs_is_2(self):
        a = run("walk-waiting.json")
        ids = ids_of(a)[:2]
        path = write(self.tmp / "t.json", json.dumps(run_with(a, ids, [pairs(a)[s] for s in ids])))
        code, out, err = main(self.exec_args(path))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: the runs hold no recovery proposal\n")

    def test_11_refusals_are_2_and_print_nothing(self):
        other = run("walk-waiting.json")
        other["chain"] = 1
        bad_chain = write(self.tmp / "other.json", json.dumps(other))
        bad_rc = write(self.tmp / "bad-rc.json", json.dumps(with_(x_receipt(), status="0x0")))
        h = x_runs()[0]["pending"][0]
        cases = {
            "token": (self.exec_args(EVID / "walk-waiting.json", token="0x1234"),
                      "error: --token is not a 0x address of 40 hex digits\n"),
            "chain": (self.exec_args(bad_chain), f"error: run 1: chain 1 is not the wanted chain {CHAIN}\n"),
            "wanted chain": (self.exec_args(EVID / "walk-waiting.json", chain=11155111),
                             f"error: run 1: chain {CHAIN} is not the wanted chain 11155111\n"),
            "receipt": (self.exec_args(INT / "x-interrupted.json", INT / "x-fresh.json", receipts=[bad_rc]),
                        f"error: receipt 1 ({h}): status is '0x0', not 0x1\n"),
            "missing receipt": (self.exec_args(INT / "x-interrupted.json", INT / "x-fresh.json"),
                                f"error: run 1: holder-enroll {h} " + FETCH.format(h=h) + "\n"),
            "missing run": (self.exec_args(self.tmp / "nope.json"), None),
        }
        for name, (args, want) in cases.items():
            with self.subTest(name):
                code, out, err = main(args)
                self.assertEqual((code, out), (2, ""), err)
                if want is None:
                    self.assertIn("cannot read --broadcast", err)
                else:
                    self.assertEqual(err, want)

    def test_11_a_token_that_looks_like_a_key_is_refused_without_echoing_it(self):
        key = "0x" + "ab" * 32
        code, out, err = main(self.exec_args(EVID / "walk-waiting.json", token=key))
        self.assertEqual((code, out), (2, ""))
        self.assertNotIn("ab" * 8, err)
        self.assertEqual(err, "error: --token is not a 0x address of 40 hex digits\n")

    def test_11_the_token_is_matched_ignoring_case(self):
        code, out, err = main(self.exec_args(EVID / "walk-waiting.json", token=TOKEN.lower()))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(out.splitlines()), 3)

    def test_11_another_token_is_2(self):
        code, out, err = main(self.exec_args(EVID / "walk-waiting.json", token="0x" + "5" * 40))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not the token", err)

    def test_11_symlink_and_directory_runs_and_receipts_are_2(self):
        link = self.tmp / "l.json"
        link.symlink_to(EVID / "walk-waiting.json")
        code, out, err = main(self.exec_args(link))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("is a symlink", err)
        code, out, err = main(self.exec_args(EVID / "walk-waiting.json", receipts=[self.tmp]))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("--receipt", err)
        self.assertIn("is not a regular file", err)

    def test_11_an_execute_after_beyond_the_calendar_is_2(self):
        a = run("walk-waiting.json")
        set_execute_after(a, 2 ** 63)
        path = write(self.tmp / "t.json", json.dumps(a))
        code, out, err = main(self.exec_args(path))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, f"error: recovery-repropose: executeAfter {2 ** 63} is not a date this tool can show\n")

    def test_11_it_writes_nothing_in_the_working_folder(self):
        work = self.sub("work")
        before = sorted(p.name for p in work.iterdir())
        for names, receipts in (([EVID / "walk-waiting.json"], []),
                                ([INT / "x-interrupted.json", INT / "x-fresh.json"], [INT / "x-receipt.json"]),
                                ([INT / "x-interrupted.json"], [])):
            args = self.exec_args(*names, receipts=receipts)
            r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=work)
            self.assertIn(r.returncode, (0, 2), r.stderr)
            self.assertEqual(sorted(p.name for p in work.iterdir()), before)
        r = subprocess.run([sys.executable, str(SCRIPT), *self.exec_args(EVID / "walk-waiting.json")],
                           capture_output=True, text=True, cwd=work)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("wait until ", r.stdout)

    def test_11_the_input_files_are_not_changed(self):
        paths = [EVID / "walk-waiting.json", INT / "x-interrupted.json", INT / "x-receipt.json"]
        before = [p.read_bytes() for p in paths]
        main(self.exec_args(EVID / "walk-waiting.json"))
        main(self.exec_args(INT / "x-interrupted.json", INT / "x-fresh.json", receipts=[INT / "x-receipt.json"]))
        self.assertEqual([p.read_bytes() for p in paths], before)

    def test_c2_a_bad_token_is_refused_before_any_file_is_read(self):
        fifo = self.tmp / "fifo.json"
        os.mkfifo(fifo)
        for broadcast in (self.tmp / "missing.json", fifo, self.tmp):
            with self.subTest(broadcast=broadcast.name):
                code, out, err = main(["walkthrough", "execute-after", "--token", "0x" + "ab" * 32, "--chain-id",
                                       str(CHAIN), "--broadcast", str(broadcast)])
                self.assertEqual((code, out, err), (2, "", "error: --token is not a 0x address of 40 hex digits\n"))

    def test_c8_an_execute_after_past_year_9999_is_2(self):
        a = run("walk-waiting.json")
        set_execute_after(a, 253402300800)
        path = write(self.tmp / "t.json", json.dumps(a))
        code, out, err = main(["walkthrough", "execute-after", "--token", TOKEN, "--chain-id", str(CHAIN),
                               "--broadcast", str(path)])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: recovery-repropose: executeAfter 253402300800 is not a date this tool can show\n")

    def test_10_the_double_interruption_records_with_every_run_and_the_receipt(self):
        from deploytool.record import record_problems
        from tests.test_evidence import DEV
        named, rc = TestDoubleInterruption().runs()
        repo, rec = dev_repo(self.tmp)
        args = ["record", "walkthrough", "--record", str(rec)]
        for i, k in enumerate(("yi", "run2", "run3", "yc")):
            args += ["--broadcast", str(write(self.tmp / f"r{i}.json", json.dumps(named[k])))]
        args += ["--receipt", str(write(self.tmp / "rc.json", json.dumps(rc)))]
        code, out, err = main(args)
        self.assertEqual((code, err), (0, ""), out)
        written = json.loads(rec.read_text(encoding="utf-8"))
        self.assertEqual(len(written["walkthrough"]), 11)
        self.assertEqual(written["walkthrough"][0]["txHash"], rc["transactionHash"])
        self.assertEqual(record_problems(written, path="deployments/devnet/TwoFactorToken.json", repo_root=str(repo),
                                         networks=DEV), [])

    # ---- walkthrough execute-after after a veto (#83 decision b) ----

    VETO = ("error: no recovery is pending: recovery-veto cancelled recovery-propose; "
            "the next Walkthrough run proposes again\n")

    def test_b1_a_run_that_ends_at_the_veto_is_refused(self):
        a = head(run("walk-waiting.json"), "recovery-veto")
        snap = Snapshot(self, [a])
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_wait([a], TOKEN, CHAIN)
        self.assertEqual(str(cm.exception), self.VETO[len("error: "):-1])
        snap.check()
        path = write(self.tmp / "t.json", json.dumps(a))
        code, out, err = main(self.exec_args(path))
        self.assertEqual((code, out, err), (2, "", self.VETO))
        work = self.sub("work")
        r = subprocess.run([sys.executable, str(SCRIPT), *self.exec_args(path)], capture_output=True, text=True,
                           cwd=work)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", self.VETO))
        self.assertEqual(list(work.iterdir()), [])

    def test_b2_the_veto_in_a_later_run_is_refused_in_either_input_order(self):
        a = run("walk-waiting.json")
        ids = ids_of(a)
        cut = ids.index("recovery-veto")
        first = run_with(a, ids[:cut], [pairs(a)[s] for s in ids[:cut]])
        second = run_with(a, ["recovery-veto"], [pairs(a)["recovery-veto"]])
        second["timestamp"] = first["timestamp"] + 1
        for runs in ([first, second], [second, first]):
            with self.assertRaises(ValueError) as cm:
                evidence.recovery_wait(runs, TOKEN, CHAIN)
            self.assertEqual(str(cm.exception), self.VETO[len("error: "):-1])
            paths = [write(self.tmp / f"b{i}.json", json.dumps(r)) for i, r in enumerate(runs)]
            code, out, err = main(self.exec_args(*paths))
            self.assertEqual((code, out, err), (2, "", self.VETO))

    def test_b3_the_veto_check_runs_after_the_receipts_are_filled(self):
        a = head(run("walk-waiting.json"), "recovery-veto")
        rc = a["receipts"].pop()
        self.assertEqual(rc["transactionHash"], a["transactions"][-1]["hash"])
        h = rc["transactionHash"]
        path = write(self.tmp / "t.json", json.dumps(a))
        code, out, err = main(self.exec_args(path, receipts=[write(self.tmp / "rc.json", json.dumps(rc))]))
        self.assertEqual((code, out, err), (2, "", self.VETO))
        code, out, err = main(self.exec_args(path))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, f"error: run 1: recovery-veto {h} " + FETCH.format(h=h) + "\n")
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_wait([a], TOKEN, CHAIN, [rc])
        self.assertEqual(str(cm.exception), self.VETO[len("error: "):-1])

    def test_b4_the_pending_proposal_is_the_last_one(self):
        a = run("walk-waiting.json")
        t1, t2 = self.event_value(a, "recovery-propose"), self.event_value(a, "recovery-repropose")
        t = head(run("walk-waiting.json"), "recovery-propose")
        self.assertEqual(evidence.recovery_wait([t], TOKEN, CHAIN), ("recovery-propose", t1))
        self.assertEqual(evidence.recovery_wait([a], TOKEN, CHAIN), ("recovery-repropose", t2))
        self.assertEqual(evidence.recovery_wait(x_runs(), TOKEN, CHAIN, [x_receipt()]), ("recovery-repropose", t2x()))
        self.assertEqual(evidence.recovery_wait(x_runs()[:2] + [], TOKEN, CHAIN, [x_receipt()]),
                         ("recovery-repropose", t2x()))
        with self.assertRaises(ValueError) as cm:
            evidence.recovery_wait([head(run("walk-waiting.json"), "holder-to-alice")], TOKEN, CHAIN)
        self.assertEqual(str(cm.exception), "the runs hold no recovery proposal")

    def test_b5_a_refusal_after_left_out_notes_prints_no_note(self):
        """#91: these runs have notes, so a CLI that printed them before a late refusal would fail here."""
        yi, yf, _ = y_runs()
        far = copy.deepcopy(yf)
        set_execute_after(far, 2 ** 63)
        cases = {
            "veto": ([head(yi, "recovery-veto"), head(yf, "recovery-veto")], self.VETO),
            "date": ([yi, far], f"error: recovery-repropose: executeAfter {2 ** 63} is not a date this tool can show\n"),
        }
        for name, (runs, want) in cases.items():
            with self.subTest(name):
                self.assertNotEqual(evidence.walkthrough_notes(runs, TOKEN, CHAIN), [])
                paths = [write(self.tmp / f"{name}{i}.json", json.dumps(r)) for i, r in enumerate(runs)]
                self.assertEqual(main(self.exec_args(*paths)), (2, "", want))

    def test_b6_both_recovery_functions_refuse_a_missing_step_and_a_repeated_hash(self):
        """#91: called directly, because the CLI runs `recovery_execute_after` first and hides `recovery_wait`."""
        a = run("walk-waiting.json")
        gap = [s for s in ids_of(a) if s != "holder-to-alice"]
        twice = copy.deepcopy(a)
        h = twice["transactions"][1]["hash"]
        twice["transactions"][4]["hash"] = h  # neither the first transaction nor its neighbour
        cases = {
            "order": (run_with(a, gap, [pairs(a)[s] for s in gap]),
                      "step holder-to-alice is missing or out of order: position 2 is alice-enroll"),
            "hash": (twice, f"transaction hash {h} appears twice (step {ids_of(a)[4]})"),
        }
        for name, (r, want) in cases.items():
            for fn in (evidence.recovery_execute_after, evidence.recovery_wait):
                with self.subTest(name, fn=fn.__name__):
                    with self.assertRaises(ValueError) as cm:
                        fn([r], TOKEN, CHAIN)
                    self.assertEqual(str(cm.exception), want)

    def test_b7_a_hash_repeated_in_a_later_run_is_refused(self):
        """#117: the other repeated-hash tests repeat it inside one run."""
        a = run("walk-waiting.json")
        later = run_with(a, ["recovery-repropose"], [pairs(a)["recovery-propose"]])
        later["timestamp"] += 1
        h = later["transactions"][0]["hash"]
        for fn in (evidence.recovery_execute_after, evidence.recovery_wait):
            with self.subTest(fn=fn.__name__):
                with self.assertRaises(ValueError) as cm:
                    fn([head(a, "recovery-veto"), later], TOKEN, CHAIN)
                self.assertEqual(str(cm.exception), f"transaction hash {h} appears twice (step recovery-repropose)")

    def test_11_the_help_names_the_options_and_no_key_or_url_option(self):
        import io
        import contextlib
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()) as o:
            cli.main(["walkthrough", "execute-after", "--help"])
        self.assertEqual(cm.exception.code, 0)
        for opt in ("--token", "--chain-id", "--broadcast", "--receipt"):
            self.assertIn(opt, o.getvalue())
        self.assertNotRegex(o.getvalue(), r"--(rpc|url|key|private|mnemonic|account|password)")

    def test_11_missing_options_are_2(self):
        for args in (["walkthrough"], ["walkthrough", "execute-after"],
                     ["walkthrough", "execute-after", "--token", TOKEN, "--chain-id", "31337"],
                     ["walkthrough", "execute-after", "--token", TOKEN, "--broadcast", str(EVID / "walk-waiting.json")],
                     ["walkthrough", "execute-after", "--chain-id", "31337", "--broadcast",
                      str(EVID / "walk-waiting.json")],
                     ["walkthrough", "execute-after", "--token", TOKEN, "--chain-id", "x", "--broadcast",
                      str(EVID / "walk-waiting.json")]):
            with self.subTest(args=args):
                r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertEqual(r.stdout, "")


class TestStatic(unittest.TestCase):
    def test_12_evidence_and_cli_read_no_environment_and_start_no_process(self):
        for name in ("evidence.py", "cli.py"):
            text = (TOOL_DIR / "deploytool" / name).read_text(encoding="utf-8")
            for word in ("subprocess", "os.environ", "getenv", "environ", "popen", "os.system", "socket", "urllib",
                         "pickle", "memoize", "import memo"):
                self.assertNotIn(word, text, f"{name}: {word}")

    def test_12_every_pattern_is_matched_in_full(self):
        import re
        for name in ("evidence.py", "cli.py"):
            text = (TOOL_DIR / "deploytool" / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"\.match\(|\.search\(|re\.findall\(", name)

    def test_12_the_receipt_files_are_read_like_the_run_files(self):
        text = (TOOL_DIR / "deploytool" / "cli.py").read_text(encoding="utf-8")
        self.assertIn('_read_json(p, "--receipt")', text)
        self.assertIn('_read_json(p, "--broadcast")', text)

    def test_12_the_fixtures_hold_no_path_url_key_or_mnemonic(self):
        words = ["abandon abandon", "/tmp", "/home", "/root", "http", "mnemonic", "private"]
        for p in sorted(INT.iterdir()):
            text = p.read_text(encoding="utf-8").lower()
            for w in words:
                self.assertNotIn(w, text, f"{p.name}: {w}")

    def test_12_the_fixtures_are_the_ones_of_the_readme(self):
        names = sorted(p.name for p in INT.iterdir())
        self.assertEqual(names, ["x-complete.json", "x-fresh.json", "x-interrupted.json", "x-receipt.json",
                                 "y-complete.json", "y-fresh.json", "y-interrupted.json"])
        readme = (TOOL_DIR / "README.md").read_text(encoding="utf-8")
        for n in names:
            self.assertIn(n, readme)

    def test_12_the_fixtures_have_the_shape_found_in_the_experiment(self):
        for flow in "xy":
            r = irun(f"{flow}-interrupted.json")
            self.assertEqual(len(ids_of(r)), 12)
            self.assertEqual(len(r["transactions"]), 12)
            self.assertEqual([t["hash"] for t in r["transactions"]].count(None), 11)
            self.assertEqual(r["receipts"], [])
            self.assertEqual(r["pending"], [r["transactions"][0]["hash"]])
        self.assertEqual(irun("x-receipt.json")["transactionHash"], irun("x-interrupted.json")["pending"][0])
        self.assertEqual(irun("x-receipt.json")["status"], "0x1")
        self.assertEqual(irun("y-interrupted.json")["pending"][0], irun("y-fresh.json")["transactions"][0]["hash"])
        self.assertEqual(ids_of(irun("x-fresh.json")), ids_of(irun("y-fresh.json"))[1:])


if __name__ == "__main__":
    unittest.main()
