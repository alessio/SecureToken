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

    def test_exposes_info_but_no_clear(self):
        square, _ = self._counted()
        square(2)
        square(2)
        info = square.cache_info()
        self.assertEqual((info["hits"], info["misses"]), (1, 1))
        self.assertFalse(hasattr(square, "cache_clear"))
