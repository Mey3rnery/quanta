"""Encryption at rest for secrets Quanta must use later (e-mail passwords, OAuth tokens).

The key comes from QUANTA_SECRET_KEY or is generated once into <data dir>/secret.key
(permissions 600). Back that file up with the database: without it, stored passwords can't
be decrypted and people have to enter them again.
"""

import os
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


@lru_cache(maxsize=8)
def _fernet(key_file: str, env_key: str | None) -> Fernet:
    if env_key:
        return Fernet(env_key.encode())
    path = Path(key_file)
    if not path.exists():
        key = Fernet.generate_key()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
    return Fernet(path.read_bytes().strip())


def _get(settings) -> Fernet:
    return _fernet(str(settings.data_dir / "secret.key"), os.environ.get("QUANTA_SECRET_KEY"))


def encrypt(settings, plaintext: str) -> str:
    return _get(settings).encrypt(plaintext.encode()).decode()


def decrypt(settings, token: str) -> str:
    try:
        return _get(settings).decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError("stored secret can't be decrypted (secret key changed?)") from None
