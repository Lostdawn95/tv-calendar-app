"""Password-based encryption for the sync bundle.

Format: ``MAGIC (4) | salt (16) | nonce (12) | AES-256-GCM ciphertext+tag``.
The key comes from scrypt(password, salt). GCM authenticates the whole
thing, so a wrong password or a changed byte fails loudly instead of giving
garbage. The magic is also bound in as associated data.
"""
from __future__ import annotations

import hashlib
import os

MAGIC = b"TVC1"
SALT_LEN = 16
NONCE_LEN = 12
# scrypt cost: 2**15 * 8 * 128 bytes = 32 MiB of memory, ~0.1-0.3 s.
# Fine on a phone, slow enough to make guessing expensive.
SCRYPT_N = 2 ** 15
SCRYPT_R = 8
SCRYPT_P = 1


class BadPassword(ValueError):
    """The password is wrong, or the file was changed or cut short."""


def _key(password: str, salt: bytes) -> bytes:
    if not password:
        raise ValueError("No sync password set (SYNC_PASSWORD).")
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
        maxmem=64 * 1024 * 1024, dklen=32,
    )


def encrypt(data: bytes, password: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    sealed = AESGCM(_key(password, salt)).encrypt(nonce, data, MAGIC)
    return MAGIC + salt + nonce + sealed


def decrypt(blob: bytes, password: str) -> bytes:
    head = len(MAGIC) + SALT_LEN + NONCE_LEN
    if len(blob) <= head + 16 or not blob.startswith(MAGIC):
        raise BadPassword("This is not a TV Calendar sync file.")
    salt = blob[len(MAGIC):len(MAGIC) + SALT_LEN]
    nonce = blob[len(MAGIC) + SALT_LEN:head]
    key = _key(password, salt)
    try:
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:          # the Android app: no wheel, use the platform's AES
        return _java_decrypt(key, nonce, blob[head:])
    try:
        return AESGCM(key).decrypt(nonce, blob[head:], MAGIC)
    except InvalidTag:
        raise BadPassword("Wrong password (or the file is damaged).") from None


def _java_decrypt(key: bytes, nonce: bytes, sealed: bytes) -> bytes:
    """AES-256-GCM through javax.crypto (Chaquopy's Java bridge). Same format:
    Java also expects the 16-byte tag at the end of the ciphertext."""
    from java import jclass  # type: ignore  # only exists inside the Android app

    Cipher = jclass("javax.crypto.Cipher")
    cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.DECRYPT_MODE,
                jclass("javax.crypto.spec.SecretKeySpec")(key, "AES"),
                jclass("javax.crypto.spec.GCMParameterSpec")(128, nonce))
    cipher.updateAAD(MAGIC)
    try:
        out = cipher.doFinal(sealed)
    except Exception as exc:   # javax.crypto.AEADBadTagException
        if "Tag" in type(exc).__name__ or "tag" in str(exc).lower():
            raise BadPassword("Wrong password (or the file is damaged).") from None
        raise
    return bytes(out)
