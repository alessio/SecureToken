"""Spec #66 tests 1 and 2: Keccak-256 and EIP-55 (vectors from `cast keccak`)."""
import unittest

from deploytool.eip55 import is_checksummed, to_checksum
from deploytool.keccak import keccak256

EIP55 = [
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
    "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
    "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
    "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
]


class TestKeccak(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(keccak256(b"").hex(),
                         "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
        self.assertEqual(keccak256(b"abc").hex(),
                         "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45")
        self.assertEqual(keccak256(b"a" * 200).hex(),
                         "96ea54061def936c4be90b518992fdc6f12f535068a256229aca54267b4d084d")

    def test_rate_boundary(self):
        self.assertEqual(keccak256(b"a" * 136).hex(),
                         "a6c4d403279fe3e0af03729caada8374b5ca54d8065329a3ebcaeb4b60aa386e")
        self.assertEqual(keccak256(b"a" * 137).hex(),
                         "d869f639c7046b4929fc92a4d988a8b22c55fbadb802c0c66ebcd484f1915f39")

    def test_selector(self):
        self.assertEqual(keccak256(b"Locked()")[:4].hex(), "0f2e5b6c")

    def test_returns_32_bytes(self):
        self.assertIsInstance(keccak256(b"x"), bytes)
        self.assertEqual(len(keccak256(b"x")), 32)

    def test_is_not_sha3(self):
        import hashlib
        self.assertNotEqual(keccak256(b""), hashlib.sha3_256(b"").digest())


class TestEip55(unittest.TestCase):
    def test_examples_from_lower_case(self):
        for addr in EIP55:
            self.assertEqual(to_checksum(addr.lower()), addr)
            self.assertEqual(to_checksum("0x" + addr[2:].upper()), addr)

    def test_is_checksummed(self):
        for addr in EIP55:
            self.assertTrue(is_checksummed(addr))
            self.assertFalse(is_checksummed(addr.lower()))
            self.assertFalse(is_checksummed("0x" + addr[2:].upper()))

    def test_one_flipped_letter(self):
        addr = EIP55[0]
        i = next(k for k, c in enumerate(addr) if k > 1 and c.isalpha())
        flipped = addr[:i] + addr[i].swapcase() + addr[i + 1:]
        self.assertFalse(is_checksummed(flipped))

    def test_bad_shapes(self):
        with self.assertRaises(ValueError):
            to_checksum("0x" + "a" * 39)
        with self.assertRaises(ValueError):
            to_checksum("0x" + "g" * 40)
        with self.assertRaises(ValueError):
            to_checksum("a" * 40)
        self.assertFalse(is_checksummed("0x" + "a" * 39))
        self.assertFalse(is_checksummed(5))


if __name__ == "__main__":
    unittest.main()
