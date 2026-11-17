"""Helpers that build temporary fixture trees and manifests for the import-tool tests."""
import hashlib
import json
import os


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_tree(root, files):
    """Create each relative POSIX path in `files` under `root` with the given bytes."""
    for rel, data in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def manifest_text(files, dropped=None, **extra):
    """Serialise a manifest. `files` maps target -> entry dict, as stored on disk."""
    doc = {"version": 1, "files": files}
    if dropped is not None:
        doc["dropped"] = dropped
    doc.update(extra)
    return json.dumps(doc)


def entry(source, data):
    """A manifest entry for a target copied byte for byte from `source`."""
    return {"source": source, "sha256": sha(data)}


def changed_entry(source, source_data, target_data, change="Path fix: test"):
    """A manifest entry for a target that deliberately differs from its source."""
    return {"source": source, "sha256": sha(target_data),
            "source_sha256": sha(source_data), "change": change}
