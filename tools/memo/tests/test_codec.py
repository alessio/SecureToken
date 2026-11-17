import math
import unittest

from memo.codec import decode, encode


class CodecTest(unittest.TestCase):
    def test_roundtrip_plain_json(self):
        v = {"a": [1, 2.5, "x", None, True, {"b": []}]}
        self.assertEqual(decode(encode(v)), v)

    def test_rejects_values_that_do_not_roundtrip(self):
        for bad in [(1, 2), {1: "a"}, {1: "a", "1": "b"}, [(1,)], {"k": (1,)},
                    float("nan"), math.inf, object(), b"x", {1, 2}]:
            with self.subTest(bad=repr(bad)), self.assertRaises(TypeError):
                encode(bad)

    def test_decode_returns_independent_copies(self):
        text = encode({"l": [1]})
        a, b = decode(text), decode(text)
        a["l"].append(2)
        self.assertEqual(b, {"l": [1]})
