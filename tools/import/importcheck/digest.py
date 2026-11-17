"""SHA-256 of a file's bytes, read in fixed-size chunks."""
import hashlib

_CHUNK = 1 << 20


def sha256_file(path) -> str:
    """Return the lowercase hex SHA-256 of the file at `path`."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()
