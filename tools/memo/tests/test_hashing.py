import hashlib
import unittest
from unittest import mock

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


# Spec #17, T1: golden keys for key format 2. These are also the cross-language fixtures for
# the JS port (#12). Each row is (args, kwargs, payload that is hashed, key).
GOLDEN_FORMAT_2 = [
    ((3,), {},
     '["2","ns","1",["tuple",[["int",3]]],["dict",[]]]',
     "d3ac7d54cb3c3f369f6564f9ee8249a089116816c31faa51d6216f30ac336d04"),
    (("a", 1.5, True, None), {"k": b"\x00\xff"},
     r'["2","ns","1",["tuple",[["str","a"],["float","1.5"],["bool",true],null]],'
     r'["dict",[["[\"str\",\"k\"]",["bytes","00ff"]]]]]',
     "ede9801286b800fbc75bef6f5bf0b9dcec13eaf29ceb6be0baec7e8a0a71e3ad"),
    ((frozenset({1, 2}),), {},
     r'["2","ns","1",["tuple",[["frozenset",["[\"int\",1]","[\"int\",2]"]]]],["dict",[]]]',
     "dd09784491946f08c12cb49af27fb9c557a3b37ee20d1beb00e7b3108da1ea88"),
    ((), {"b": 2, "a": 1},
     r'["2","ns","1",["tuple",[]],'
     r'["dict",[["[\"str\",\"a\"]",["int",1]],["[\"str\",\"b\"]",["int",2]]]]]',
     "e027f3437ad12ecc216392cd28dc3ecf50fa1d8806fa97ceb49776d26c816a8b"),
    (("\xe9",), {},
     '["2","ns","1",["tuple",[["str","\\u00e9"]]],["dict",[]]]',  # non-ASCII is escaped
     "c89821732ef796d441881c7435b53f5431517ead47ac8f42daf761256c43e498"),
]


class KeyFormatTest(unittest.TestCase):
    def test_golden_keys_for_format_2(self):
        for args, kwargs, _payload, key in GOLDEN_FORMAT_2:
            with self.subTest(args=args, kwargs=kwargs):
                self.assertEqual(stable_key("ns", "1", args, kwargs), key)

    def test_golden_payloads_hash_to_golden_keys(self):
        # Fixture integrity only: the table is self-consistent, independently of the code.
        for args, _kwargs, payload, key in GOLDEN_FORMAT_2:
            with self.subTest(args=args):
                self.assertEqual(hashlib.sha256(payload.encode()).hexdigest(), key)

    def test_format_is_2_and_exported(self):
        import memo
        import memo.hashing
        self.assertEqual(memo.hashing.FORMAT, "2")
        self.assertIs(memo.FORMAT, memo.hashing.FORMAT)
        self.assertIn("FORMAT", memo.__all__)

    def test_format_is_part_of_the_key(self):
        args, kwargs, _payload, key = GOLDEN_FORMAT_2[0]
        with mock.patch("memo.hashing.FORMAT", "3"):
            self.assertNotEqual(stable_key("ns", "1", args, kwargs), key)
            self.assertRegex(stable_key("ns", "1", args, kwargs), r"^[0-9a-f]{64}$")
