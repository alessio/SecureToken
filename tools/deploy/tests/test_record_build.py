"""Spec #66 tests 3 and 4: build_record from the real fixtures, and its refusals."""
import copy
import unittest

from deploytool.networks import NETWORKS
from deploytool.record import build_record

from tests.helpers import FULL_COMMIT, RELEASE, artifact, expected_record, run_latest


def build(run=None, art=None, **kw):
    args = dict(network="sepolia", release=RELEASE, commit=FULL_COMMIT)
    args.update(kw)
    return build_record(run if run is not None else run_latest(), art if art is not None else artifact(), **args)


class TestBuild(unittest.TestCase):
    def test_equals_expected_record(self):
        self.assertEqual(build(), expected_record())

    def test_key_order(self):
        self.assertEqual(list(build()), list(expected_record()))
        self.assertEqual(list(build()["constructorArgs"]), ["name", "symbol", "supply", "recoveryDelay"])

    def test_types(self):
        r = build()
        self.assertIsInstance(r["blockNumber"], int)
        self.assertIsInstance(r["constructorArgs"]["supply"], str)
        self.assertEqual(r["verified"], "")
        self.assertEqual((r["walkthrough"], r["revertChecks"]), ([], []))

    def test_networks(self):
        self.assertEqual(NETWORKS, {"sepolia": {"chainId": 11155111, "explorer": "https://sepolia.etherscan.io"}})


class TestBuildRefusals(unittest.TestCase):
    def refuses(self, text, **kw):
        with self.assertRaises(ValueError) as cm:
            build(**kw)
        self.assertIn(text, str(cm.exception))

    def test_no_create(self):
        run = run_latest()
        run["transactions"][0]["transactionType"] = "CALL"
        self.refuses("CREATE", run=run)

    def test_two_creates(self):
        run = run_latest()
        run["transactions"].append(copy.deepcopy(run["transactions"][0]))
        self.refuses("CREATE", run=run)

    def test_receipt_failed(self):
        run = run_latest()
        run["receipts"][0]["status"] = "0x0"
        self.refuses("status", run=run)

    def test_receipt_missing(self):
        run = run_latest()
        run["receipts"] = []
        self.refuses("receipt", run=run)

    def test_wrong_chain(self):
        run = run_latest()
        run["chain"] = 31337
        self.refuses("chain", run=run)

    def test_unknown_network(self):
        self.refuses("network", network="localhost")

    def test_short_commit(self):
        self.refuses("commit", commit="c3dccf3")

    def test_commit_not_matching_run(self):
        self.refuses("commit", commit="ee1fea2" + FULL_COMMIT[7:])

    def test_upper_case_commit(self):
        self.refuses("commit", commit="c3dccf3" + FULL_COMMIT[7:].upper())

    def test_artifact_one_byte_different(self):
        art = artifact()
        obj = art["bytecode"]["object"]
        i = 100
        art["bytecode"]["object"] = obj[:i] + ("0" if obj[i] != "0" else "1") + obj[i + 1:]
        self.refuses("creation code", art=art)

    def test_does_not_modify_inputs(self):
        run, art = run_latest(), artifact()
        before = (copy.deepcopy(run), copy.deepcopy(art))
        build(run=run, art=art)
        self.assertEqual((run, art), before)


if __name__ == "__main__":
    unittest.main()
