"""Spec #66 tests 5 to 7: record_problems, one rule per test, and the deployments/ folder rules."""
import copy
import json
import unittest

from deploytool.networks import NETWORKS
from deploytool.record import record_problems
from deploytool.repo_check import repo_problems

from tests.helpers import RELEASE, TmpCase, expected_record, make_repo, readme_md, write

PATH = "deployments/sepolia/TwoFactorToken.json"
TX2 = "0x" + "ab" * 32
TX3 = "0x" + "cd" * 32
OTHER = "0x" + "11" * 20


class RecordCase(TmpCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)

    def problems(self, rec, path=PATH, **kw):
        return record_problems(rec, path=path, repo_root=str(self.repo), **kw)

    def one(self, rec, field, **kw):
        probs = self.problems(rec, **kw)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn(PATH if "path" not in kw else kw["path"], probs[0])
        self.assertIn(field, probs[0])

    def mut(self, **kw):
        rec = expected_record()
        rec.update(kw)
        return rec


class TestValid(RecordCase):
    def test_expected_record_is_valid(self):
        self.assertEqual(self.problems(expected_record()), [])

    def test_valid_with_evidence(self):
        rec = self.mut(walkthrough=[{"step": "enroll-alice", "txHash": TX2, "blockNumber": 1},
                                    {"step": "send-to-clare", "txHash": TX3, "blockNumber": 9}],
                       revertChecks=[{"check": "replay", "error": "BadNonce", "block": 3}],
                       verified="https://sepolia.etherscan.io/address/0x5FbDB2315678afecb367f032d93F642f64180aa3#code")
        self.assertEqual(self.problems(rec), [])

    def test_test_network_allowed_through_parameter(self):
        nets = {"anvil31337": {"chainId": 31337, "explorer": "http://x"}}
        rec = self.mut(network="anvil31337", chainId=31337)
        path = "deployments/anvil31337/TwoFactorToken.json"
        self.assertEqual(record_problems(rec, path=path, repo_root=str(self.repo), networks=nets), [])
        self.assertTrue(record_problems(rec, path=path, repo_root=str(self.repo)))


class TestRules(RecordCase):
    def test_unknown_key(self):
        rec = self.mut(extra=1)
        self.one(rec, "extra")

    def test_missing_walkthrough(self):
        rec = expected_record()
        del rec["walkthrough"]
        self.one(rec, "walkthrough")

    def test_chain_id(self):
        self.one(self.mut(chainId=1), "chainId")

    def test_chain_id_bool(self):
        self.one(self.mut(chainId=True), "chainId")

    def test_lower_case_address(self):
        self.one(self.mut(address=expected_record()["address"].lower()), "address")

    def test_zero_address(self):
        self.one(self.mut(address="0x" + "0" * 40), "address")

    def test_zero_deployer(self):
        self.one(self.mut(deployer="0x" + "0" * 40), "deployer")

    def test_tx_hash_63_digits(self):
        self.one(self.mut(txHash="0x" + "a" * 63), "txHash")

    def test_tx_hash_upper_case(self):
        self.one(self.mut(txHash="0x" + "A" * 64), "txHash")

    def test_block_number_bool(self):
        self.one(self.mut(blockNumber=True), "blockNumber")

    def test_block_number_string(self):
        self.one(self.mut(blockNumber="5"), "blockNumber")

    def test_block_number_negative(self):
        self.one(self.mut(blockNumber=-1), "blockNumber")

    def test_commit_short(self):
        self.one(self.mut(commit="c3dccf3"), "commit")

    def test_commit_upper(self):
        self.one(self.mut(commit="C" * 40), "commit")

    def test_contract_name_mismatch(self):
        self.one(self.mut(contract="Token"), "contract")

    def args(self, **kw):
        a = copy.deepcopy(expected_record()["constructorArgs"])
        a.update(kw)
        return self.mut(constructorArgs=a)

    def test_supply_forms(self):
        for bad in ("1e24", "-1", "01", "0", "", 5, "+5", " 5", "5.0"):
            with self.subTest(supply=bad):
                self.one(self.args(supply=bad), "supply")

    def test_recovery_delay_bounds(self):
        for bad in (172799, 2592001, "172800", True):
            with self.subTest(delay=bad):
                self.one(self.args(recoveryDelay=bad), "recoveryDelay")
        for ok in (172800, 2592000):
            self.assertEqual(self.problems(self.args(recoveryDelay=ok)), [])

    def test_empty_name_and_symbol(self):
        self.one(self.args(name=""), "name")
        self.one(self.args(symbol=""), "symbol")

    def test_constructor_args_keys(self):
        a = copy.deepcopy(expected_record()["constructorArgs"])
        a["extra"] = 1
        self.one(self.mut(constructorArgs=a), "constructorArgs")

    def test_solc(self):
        c = copy.deepcopy(expected_record()["compiler"])
        c["solc"] = "0.8.25"
        self.one(self.mut(compiler=c), "solc")

    def test_compiler_types(self):
        c = copy.deepcopy(expected_record()["compiler"])
        c["runs"] = True
        self.one(self.mut(compiler=c), "runs")

    def test_release_folder_missing(self):
        (self.repo / "releases" / RELEASE / "RELEASE.md").unlink()
        self.one(expected_record(), "release")

    def test_release_path_traversal(self):
        # The target has a RELEASE.md, so only the name rule can refuse it.
        self.one(self.mut(release="../releases/" + RELEASE), "release")

    def test_verified_other_address(self):
        self.one(self.mut(verified=f"https://sepolia.etherscan.io/address/{OTHER}#code"), "verified")

    def test_verified_mainnet(self):
        a = expected_record()["address"]
        self.one(self.mut(verified=f"https://etherscan.io/address/{a}#code"), "verified")

    def test_walkthrough_bad_step(self):
        self.one(self.mut(walkthrough=[{"step": "Enroll Alice", "txHash": TX2, "blockNumber": 2}]), "walkthrough")

    def test_walkthrough_duplicate_hash(self):
        w = [{"step": "a", "txHash": TX2, "blockNumber": 2}, {"step": "b", "txHash": TX2, "blockNumber": 3}]
        self.one(self.mut(walkthrough=w), "walkthrough")

    def test_walkthrough_block_before_deployment(self):
        rec = self.mut(blockNumber=10, walkthrough=[{"step": "a", "txHash": TX2, "blockNumber": 9}])
        self.one(rec, "walkthrough")

    def test_walkthrough_entry_keys(self):
        self.one(self.mut(walkthrough=[{"step": "a", "txHash": TX2, "blockNumber": 2, "x": 1}]), "walkthrough")
        self.one(self.mut(walkthrough=[{"step": "a", "txHash": TX2}]), "walkthrough")

    def test_walkthrough_not_a_list(self):
        self.one(self.mut(walkthrough={}), "walkthrough")

    def test_revert_check_error_name(self):
        self.one(self.mut(revertChecks=[{"check": "replay", "error": "badNonce", "block": 2}]), "revertChecks")

    def test_revert_check_step_name(self):
        self.one(self.mut(revertChecks=[{"check": "Replay!", "error": "BadNonce", "block": 2}]), "revertChecks")

    def test_revert_check_block_before_deployment(self):
        rec = self.mut(blockNumber=5, revertChecks=[{"check": "replay", "error": "BadNonce", "block": 4}])
        self.one(rec, "revertChecks")

    def test_file_name_must_be_contract(self):
        self.one(expected_record(), "TwoFactorToken", path="deployments/sepolia/Token.json")

    def test_network_must_match_folder(self):
        self.one(self.mut(network="mainnet"), "network")

    def test_folder_not_in_networks(self):
        probs = self.problems(self.mut(network="localhost", chainId=31337),
                              path="deployments/localhost/TwoFactorToken.json")
        self.assertTrue(probs)
        self.assertTrue(all("localhost" in p for p in probs))

    def test_not_a_dict(self):
        probs = self.problems([])
        self.assertEqual(len(probs), 1)

    def test_default_networks_object_is_not_mutated(self):
        before = copy.deepcopy(NETWORKS)
        self.problems(expected_record())
        self.assertEqual(NETWORKS, before)


class TestFolders(TmpCase):
    def repo(self):
        return make_repo(self.tmp)

    def test_localhost_folder(self):
        repo = self.repo()
        write(repo / "deployments" / "localhost" / "TwoFactorToken.json", "{}\n")
        probs = repo_problems(str(repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("deployments/localhost", probs[0])

    def test_31337_and_anvil_folders(self):
        repo = self.repo()
        for name in ("31337", "anvil"):
            write(repo / "deployments" / name / ".gitkeep", "")
        probs = repo_problems(str(repo))
        self.assertEqual(len(probs), 2, probs)

    def test_stray_file_in_network_folder(self):
        repo = self.repo()
        write(repo / "deployments" / "sepolia" / "notes.txt", "x")
        probs = repo_problems(str(repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("notes.txt", probs[0])

    def test_readme_and_gitkeep_are_fine(self):
        repo = self.repo()
        write(repo / "deployments" / "README.md", "# d\n")
        write(repo / "deployments" / "sepolia" / ".gitkeep", "")
        self.assertEqual(repo_problems(str(repo)), [])

    def test_stray_file_at_top(self):
        repo = self.repo()
        write(repo / "deployments" / "notes.txt", "x")
        probs = repo_problems(str(repo))
        self.assertEqual(len(probs), 1, probs)

    def test_unparseable_record(self):
        repo = self.repo()
        write(repo / "deployments" / "sepolia" / "TwoFactorToken.json", "{not json")
        probs = repo_problems(str(repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("TwoFactorToken.json", probs[0])

    def test_record_problems_are_reported_with_path(self):
        repo = make_repo(self.tmp, record={**expected_record(), "chainId": 1})
        probs = repo_problems(str(repo))
        self.assertEqual(len(probs), 1)
        self.assertIn("deployments/sepolia/TwoFactorToken.json", probs[0])
        self.assertIn("chainId", probs[0])

    def test_repo_with_only_a_readme_has_no_problems(self):
        write(self.tmp / "README.md", readme_md())
        self.assertEqual(repo_problems(str(self.tmp)), [])
        json.dumps(1)


if __name__ == "__main__":
    unittest.main()
