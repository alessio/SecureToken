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

    def test_decode_rejects_non_standard_constants(self):
        for text in ["NaN", "Infinity", "-Infinity", "[1,NaN]", '{"a":Infinity}']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                decode(text)

    def test_decode_rejects_invalid_json_with_value_error(self):
        with self.assertRaises(ValueError):
            decode("{not json")

    def test_decode_keeps_strings_and_finite_floats(self):
        self.assertEqual(decode('"NaN"'), "NaN")
        self.assertEqual(decode("[1.5]"), [1.5])

    def test_decode_rejects_numbers_that_overflow_to_infinity(self):
        # Valid JSON syntax, but json.loads turns them into inf, which encode() rejects.
        for text in ["1e999", "-1e999", "[1e400]", '{"a":-1e309}']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                decode(text)

    def test_decode_keeps_the_largest_finite_float_and_underflow(self):
        self.assertEqual(decode("1.7976931348623157e308"), 1.7976931348623157e308)
        self.assertEqual(decode("1e-999"), 0.0)  # underflow is finite
