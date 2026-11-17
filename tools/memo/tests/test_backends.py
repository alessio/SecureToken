import os
import tempfile
import unittest

from memo.backends import DiskBackend, MemoryLRU, MISSING


class MemoryLRUTest(unittest.TestCase):
    def test_get_missing(self):
        self.assertIs(MemoryLRU(2).get("k"), MISSING)

    def test_evicts_least_recently_used(self):
        lru = MemoryLRU(2)
        lru.set("a", 1)
        lru.set("b", 2)
        lru.get("a")          # a is now most recent
        lru.set("c", 3)       # evicts b
        self.assertEqual(lru.get("a"), 1)
        self.assertIs(lru.get("b"), MISSING)
        self.assertEqual(lru.get("c"), 3)
        self.assertEqual(len(lru), 2)

    def test_stores_falsy_values(self):
        lru = MemoryLRU(2)
        lru.set("n", None)
        self.assertIsNone(lru.get("n"))

    def test_rejects_non_positive_size(self):
        with self.assertRaises(ValueError):
            MemoryLRU(0)


class DiskBackendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_and_shared_between_instances(self):
        DiskBackend(self.root, max_entries=10).set("ab12", {"v": [1, 2]})
        self.assertEqual(DiskBackend(self.root, max_entries=10).get("ab12"),
                         {"v": [1, 2]})

    def test_missing(self):
        self.assertIs(DiskBackend(self.root, 10).get("ffff"), MISSING)

    def test_corrupt_entry_is_a_miss(self):
        d = DiskBackend(self.root, 10)
        d.set("abcd", 1)
        with open(d._path("abcd"), "w") as fh:
            fh.write("{not json")
        self.assertIs(d.get("abcd"), MISSING)

    def test_evicts_oldest_beyond_max_entries(self):
        d = DiskBackend(self.root, max_entries=2)
        for i, key in enumerate(["aa01", "aa02", "aa03"]):
            d.set(key, i)
            os.utime(d._path(key), (1000 + i, 1000 + i))
        d.set("aa04", 4)
        self.assertIs(d.get("aa01"), MISSING)
        self.assertEqual(d.stats()["entries"], 2)

    def test_clear_removes_everything(self):
        d = DiskBackend(self.root, 10)
        d.set("aa01", 1)
        self.assertEqual(d.clear(), 1)
        self.assertEqual(d.stats()["entries"], 0)

    def test_rejects_non_json_values(self):
        with self.assertRaises(TypeError):
            DiskBackend(self.root, 10).set("aa01", object())
