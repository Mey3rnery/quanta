"""Content-addressed attachment storage: files live at <root>/<sha[:2]>/<sha>."""

import hashlib
import os
import tempfile
from pathlib import Path
from typing import BinaryIO

CHUNK = 1 << 20


def path_for(root: Path, sha256: str) -> Path:
    return root / sha256[:2] / sha256


def store(root: Path, stream: BinaryIO) -> tuple[str, int]:
    """Stream a file into storage, returning (sha256, size). Identical files are stored once."""
    digest = hashlib.sha256()
    size = 0
    fd, tmp = tempfile.mkstemp(dir=root, prefix=".upload-")
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := stream.read(CHUNK):
                digest.update(chunk)
                out.write(chunk)
                size += len(chunk)
        sha = digest.hexdigest()
        dest = path_for(root, sha)
        if dest.exists():
            os.unlink(tmp)
        else:
            dest.parent.mkdir(exist_ok=True)
            os.replace(tmp, dest)
            dest.chmod(0o444)
        return sha, size
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def verify(root: Path, sha256: str) -> bool:
    p = path_for(root, sha256)
    if not p.exists():
        return False
    digest = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest() == sha256
