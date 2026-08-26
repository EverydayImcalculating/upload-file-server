"""
Zero-knowledge file encryption.

The server never persists a caller-supplied passphrase. It is used only
in-memory, for the duration of a single request, to derive a symmetric key
via Argon2id (memory-hard, GPU/ASIC resistant). Files are encrypted with
AES-256-GCM (authenticated encryption) using a random salt/nonce per file.

Even a full compromise of the disk + database does not reveal file
contents or filenames without the passphrase, provided the passphrase
itself has adequate entropy.
"""
from __future__ import annotations

import os

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import settings

SALT_SIZE = 16
NONCE_SIZE = 12
TAG_SIZE = 16
KEY_SIZE = 32  # AES-256


class DecryptionError(Exception):
    """Raised when the passphrase is wrong or ciphertext was tampered with."""


def new_salt() -> bytes:
    return os.urandom(SALT_SIZE)


def new_nonce() -> bytes:
    return os.urandom(NONCE_SIZE)


def derive_key(passphrase: str, salt: bytes) -> bytes:
    """Derive a 32-byte key from a passphrase using Argon2id."""
    return hash_secret_raw(
        secret=passphrase.encode("utf-8"),
        salt=salt,
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_kb,
        parallelism=settings.argon2_parallelism,
        hash_len=KEY_SIZE,
        type=Type.ID,
    )


def encrypt_bytes(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
    """One-shot AEAD encryption for small values (e.g. filenames). Returns (ciphertext, tag)."""
    aesgcm = AESGCM(key)
    ct_and_tag = aesgcm.encrypt(nonce, plaintext, aad)
    return ct_and_tag[:-TAG_SIZE], ct_and_tag[-TAG_SIZE:]


def decrypt_bytes(key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes, aad: bytes) -> bytes:
    aesgcm = AESGCM(key)
    try:
        return aesgcm.decrypt(nonce, ciphertext + tag, aad)
    except InvalidTag as exc:
        raise DecryptionError("invalid passphrase or corrupted data") from exc


class StreamEncryptor:
    """Streaming AES-256-GCM encryptor for large file bodies."""

    def __init__(self, key: bytes, nonce: bytes, aad: bytes):
        self._enc = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
        self._enc.authenticate_additional_data(aad)

    def update(self, chunk: bytes) -> bytes:
        return self._enc.update(chunk)

    def finalize(self) -> tuple[bytes, bytes]:
        tail = self._enc.finalize()
        return tail, self._enc.tag


class StreamDecryptor:
    """Streaming AES-256-GCM decryptor. Caller MUST check `tag_valid` after
    consuming the whole stream before trusting the output was untampered."""

    def __init__(self, key: bytes, nonce: bytes, tag: bytes, aad: bytes):
        self._dec = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        self._dec.authenticate_additional_data(aad)
        self._finalized = False
        self.tag_valid = False

    def update(self, chunk: bytes) -> bytes:
        return self._dec.update(chunk)

    def finalize(self) -> bytes:
        try:
            tail = self._dec.finalize()
            self.tag_valid = True
            return tail
        except InvalidTag as exc:
            self._finalized = True
            raise DecryptionError("invalid passphrase or corrupted data") from exc
