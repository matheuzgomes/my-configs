"""The folder a plugin root keeps its server socket, lock and compiled client in, apart from every other root sharing the data folder."""

import hashlib
from pathlib import Path

KEY_LENGTH = 16


def folder(data: Path, root: Path) -> Path:
    """The runtime folder of the plugin root under data, named by a digest of its resolved path. It is not created."""
    key: str = hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:KEY_LENGTH]
    return data / "runtime" / key
