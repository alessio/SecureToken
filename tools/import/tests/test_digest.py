import hashlib
import os
import tempfile
import unittest

from importcheck.digest import sha256_file


class Sha256FileTest(unittest.TestCase):
    def _hash(self, data):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "f.bin")
            with open(path, "wb") as f:
                f.write(data)
            return sha256_file(path)

    def test_empty_file(self):
        self.assertEqual(
            self._hash(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")

    def test_matches_hashlib_on_binary_data(self):
        data = bytes(range(256)) * 10
        self.assertEqual(self._hash(data), hashlib.sha256(data).hexdigest())

    def test_file_larger_than_one_read_chunk(self):
        data = os.urandom(3 * 1024 * 1024 + 7)
        self.assertEqual(self._hash(data), hashlib.sha256(data).hexdigest())

    def test_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(FileNotFoundError):
                sha256_file(os.path.join(root, "absent"))


if __name__ == "__main__":
    unittest.main()
