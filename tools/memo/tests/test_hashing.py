import unittest

from memo.hashing import stable_key


class StableKeyTest(unittest.TestCase):
    def test_same_inputs_same_key(self):
        self.assertEqual(stable_key("ns", "1", (1, "a"), {"b": 2}),
                         stable_key("ns", "1", (1, "a"), {"b": 2}))

    def test_kwarg_order_does_not_matter(self):
        self.assertEqual(stable_key("ns", "1", (), {"a": 1, "b": 2}),
                         stable_key("ns", "1", (), {"b": 2, "a": 1}))

    def test_namespace_version_and_args_change_key(self):
        base = stable_key("ns", "1", (1,), {})
        self.assertNotEqual(base, stable_key("other", "1", (1,), {}))
        self.assertNotEqual(base, stable_key("ns", "2", (1,), {}))
        self.assertNotEqual(base, stable_key("ns", "1", (2,), {}))

    def test_type_sensitive(self):
        self.assertNotEqual(stable_key("ns", "1", (1,), {}),
                            stable_key("ns", "1", ("1",), {}))

    def test_bytes_and_nested_containers(self):
        k = stable_key("ns", "1", (b"\x00\xff", [1, {"x": (2, 3)}]), {})
        self.assertRegex(k, r"^[0-9a-f]{64}$")

    def test_set_and_frozenset_differ(self):
        self.assertNotEqual(stable_key("ns", "1", ({1},), {}),
                            stable_key("ns", "1", (frozenset({1}),), {}))

    def test_subclasses_rejected(self):
        class bytes_(str):
            pass
        bytes_.__name__ = "bytes"

        class MyDict(dict):
            pass

        for bad in (bytes_("ab"), MyDict(a=1), _IntSub(1)):
            with self.subTest(bad=type(bad)), self.assertRaises(TypeError):
                stable_key("ns", "1", (bad,), {})

    def test_bool_and_int_differ(self):
        self.assertNotEqual(stable_key("ns", "1", (True,), {}),
                            stable_key("ns", "1", (1,), {}))

    def test_unhashable_type_rejected(self):
        with self.assertRaises(TypeError):
            stable_key("ns", "1", (object(),), {})


class _IntSub(int):
    pass
