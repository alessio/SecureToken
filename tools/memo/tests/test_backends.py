import os
from pathlib import Path
import tempfile
import unittest

from memo.backends import DiskBackend, MemoryLRU, MISSING
from memo.admin import clear_cache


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
        DiskBackend(self.root, max_entries=10).set_text("ab12", '{"v":[1,2]}')
        self.assertEqual(DiskBackend(self.root, max_entries=10).get_text("ab12"),
                         '{"v":[1,2]}')

    def test_missing(self):
        self.assertIs(DiskBackend(self.root, 10).get_text("ffff"), MISSING)

    def test_corrupt_entry_is_a_miss(self):
        d = DiskBackend(self.root, 10)
        d.set_text("abcd", "1")
        with open(d._path("abcd"), "w") as fh:
            fh.write("{not json")
        self.assertIs(d.get_text("abcd"), MISSING)

    def test_entry_that_is_not_utf8_is_a_miss(self):
        d = DiskBackend(self.root, 10)
        d.set_text("abcd", "1")
        with open(d._path("abcd"), "wb") as fh:
            fh.write(b"\xff\xfe\x80 not utf-8")
        self.assertIs(d.get_text("abcd"), MISSING)

    def test_evicts_oldest_beyond_max_entries(self):
        d = DiskBackend(self.root, max_entries=2)
        for i, key in enumerate(["aa01", "aa02", "aa03"]):
            d.set_text(key, str(i))
            os.utime(d._path(key), (1000 + i, 1000 + i))
        d.set_text("aa04", "4")
        self.assertIs(d.get_text("aa01"), MISSING)
        self.assertEqual(d.stats()["entries"], 2)

    def test_clear_cache_removes_entries_and_orphan_temp_files(self):
        d = DiskBackend(self.root, 10)
        d.set_text("aa01", "1")
        orphan = os.path.join(self.root, "aa", "xyz.tmp")
        open(orphan, "w").close()
        self.assertEqual(clear_cache(self.root), 2)
        self.assertEqual(d.stats()["entries"], 0)
        self.assertFalse(os.path.exists(orphan))

    def test_backend_exposes_no_clear(self):
        self.assertFalse(hasattr(DiskBackend, "clear"))

    def test_failed_write_leaves_no_temp_file(self):
        d = DiskBackend(self.root, 10)
        real_replace = os.replace

        def boom(*a, **k):
            raise OSError("replace failed")

        os.replace = boom
        try:
            with self.assertRaises(OSError):
                d.set_text("aa01", "1")
        finally:
            os.replace = real_replace
        self.assertEqual(list(Path(self.root).rglob("*.tmp")), [])

    def test_entries_vanishing_concurrently_do_not_crash(self):
        d = DiskBackend(self.root, max_entries=1)
        d.set_text("aa01", "1")
        real_entries = d._entries

        def racing_entries():
            paths = real_entries()
            for p in paths:
                p.unlink()  # another thread evicts/clears between glob and stat
            return paths

        d._entries = racing_entries
        d.set_text("aa02", "2")  # triggers eviction over a vanished entry
        self.assertIsInstance(d.stats()["entries"], int)

    def test_non_standard_constants_are_a_miss(self):
        d = DiskBackend(self.root, 10)
        for text in ["NaN", "[1,NaN]", '{"a":Infinity}', "-Infinity"]:
            with self.subTest(entry=text):
                d.set_text("abcd", text)
                self.assertIs(d.get_text("abcd"), MISSING)

    def test_standard_entries_that_look_like_constants_are_returned_unchanged(self):
        d = DiskBackend(self.root, 10)
        for text in ['"NaN"', "[1.5]"]:
            with self.subTest(entry=text):
                d.set_text("abcd", text)
                self.assertEqual(d.get_text("abcd"), text)

    def test_stats_tolerates_an_entry_removed_between_glob_and_stat(self):
        d = DiskBackend(self.root, max_entries=10)  # nothing is evicted
        texts = {"aa01": "1", "aa02": "[2,2]", "aa03": '{"c":333}'}  # distinct sizes
        for key, text in texts.items():
            d.set_text(key, text)
        real_entries = d._entries
        removed = []

        def racing_entries():
            paths = real_entries()
            paths[0].unlink()  # another thread evicts one entry after the glob
            removed.append(paths[0])
            return paths

        d._entries = racing_entries
        stats = d.stats()
        self.assertEqual(len(removed), 1)
        survivors = [k for k in texts if d._path(k) != removed[0]]
        self.assertEqual(len(survivors), 2)
        self.assertEqual(stats["entries"], 2)
        self.assertEqual(stats["bytes"], sum(len(texts[k].encode()) for k in survivors))
