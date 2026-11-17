import tempfile
import unittest

from memo.backends import DiskBackend
from memo.cache import memoize


class MemoizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.disk = DiskBackend(self.tmp.name, max_entries=100)

    def tearDown(self):
        self.tmp.cleanup()

    def _counted(self, **kw):
        calls = []

        @memoize(namespace="t.square", version="1", disk=self.disk, **kw)
        def square(x):
            calls.append(x)
            return x * x

        return square, calls

    def test_computes_once_in_process(self):
        square, calls = self._counted()
        self.assertEqual(square(3), 9)
        self.assertEqual(square(3), 9)
        self.assertEqual(calls, [3])

    def test_shared_across_processes_via_disk(self):
        first, _ = self._counted()
        first(4)
        second, calls = self._counted()   # fresh in-memory LRU
        self.assertEqual(second(4), 16)
        self.assertEqual(calls, [])

    def test_version_bump_invalidates(self):
        square, _ = self._counted()
        square(5)
        calls = []

        @memoize(namespace="t.square", version="2", disk=self.disk)
        def square_v2(x):
            calls.append(x)
            return x * x

        square_v2(5)
        self.assertEqual(calls, [5])

    def test_memory_only_mode(self):
        calls = []

        @memoize(namespace="t.mem", version="1", disk=None)
        def f(x):
            calls.append(x)
            return x

        f(1)
        f(1)
        self.assertEqual(calls, [1])
        self.assertEqual(self.disk.stats()["entries"], 0)

    def _returning(self, value, disk):
        @memoize(namespace="t.ret." + repr(value), version="1", disk=disk)
        def f():
            return value
        return f

    def test_non_json_results_raise_on_every_call_with_and_without_disk(self):
        for disk in (self.disk, None):
            for bad in [(1, 2), {1: "a"}, {1: "a", "1": "b"}, float("nan"), object()]:
                f = self._returning(bad, disk)
                with self.subTest(bad=repr(bad), disk=disk is not None):
                    with self.assertRaises(TypeError):
                        f()
                    with self.assertRaises(TypeError):
                        f()
        self.assertEqual(self.disk.stats()["entries"], 0)

    def test_every_tier_returns_equal_values(self):
        value = {"a": [1, {"b": 2.5}], "c": None}
        first, _ = self._returning(value, self.disk), None
        self.assertEqual(first(), value)          # computed
        self.assertEqual(first(), value)          # memory tier
        self.assertEqual(self._returning(value, self.disk)(), value)  # disk tier

    def test_returned_values_are_isolated_from_the_cache(self):
        square, _ = self._counted()
        calls = []

        @memoize(namespace="t.list", version="1", disk=self.disk)
        def lst():
            calls.append(1)
            return [1, 2]

        lst().append(99)
        lst().append(99)
        self.assertEqual(lst(), [1, 2])
        self.assertEqual(len(calls), 1)

    def test_disk_write_failure_warns_and_still_returns(self):
        class FailingDisk(DiskBackend):
            def set_text(self, key, text):
                raise OSError("disk full")

        @memoize(namespace="t.fail", version="1",
                 disk=FailingDisk(self.tmp.name, max_entries=10))
        def f(x):
            return x + 1

        with self.assertWarns(RuntimeWarning):
            self.assertEqual(f(1), 2)

    def test_exposes_info_but_no_clear(self):
        square, _ = self._counted()
        square(2)
        square(2)
        info = square.cache_info()
        self.assertEqual((info["hits"], info["misses"]), (1, 1))
        self.assertFalse(hasattr(square, "cache_clear"))
