import base64
import binascii
import hashlib
import hmac
import os
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_TOKEN_PREFIX = "v1:"
_NONCE_BYTES = 12
_HEX_KEY = re.compile(r"[0-9a-fA-F]{64}\Z")


def derive_key(master_key_hex: str) -> bytes:
    if not isinstance(master_key_hex, str) or not _HEX_KEY.fullmatch(master_key_hex):
        raise ValueError("ENCRYPTION_KEY must be 64 hexadecimal characters")
    return bytes.fromhex(master_key_hex)


def _as_bytes(value: str | bytes) -> bytes:
    return value.encode("utf-8") if isinstance(value, str) else value


def _encode_urlsafe(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_urlsafe(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True)


def _resolve_key(master_key_hex: str | None) -> bytes:
    return derive_key(
        master_key_hex if master_key_hex is not None else get_settings().encryption_key
    )


def encrypt_secret(plaintext: str, master_key_hex: str | None = None) -> str:
    nonce = os.urandom(_NONCE_BYTES)
    ciphertext = AESGCM(_resolve_key(master_key_hex)).encrypt(
        nonce, plaintext.encode("utf-8"), None
    )
    return _TOKEN_PREFIX + _encode_urlsafe(nonce + ciphertext)


def decrypt_secret(token: str, master_key_hex: str | None = None) -> str:
    if not token.startswith(_TOKEN_PREFIX):
        raise ValueError("Malformed encrypted token")
    try:
        raw = _decode_urlsafe(token[len(_TOKEN_PREFIX) :])
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Malformed encrypted token") from exc
    if len(raw) <= _NONCE_BYTES:
        raise ValueError("Malformed encrypted token")
    try:
        plaintext = AESGCM(_resolve_key(master_key_hex)).decrypt(
            raw[:_NONCE_BYTES], raw[_NONCE_BYTES:], None
        )
        return plaintext.decode("utf-8")
    except (InvalidTag, UnicodeDecodeError) as exc:
        raise ValueError("Encrypted token authentication failed") from exc


def sha256_hex(value: str | bytes) -> str:
    return hashlib.sha256(_as_bytes(value)).hexdigest()


def hmac_sha256(payload: str | bytes, secret: str) -> str:
    return hmac.new(_as_bytes(secret), _as_bytes(payload), hashlib.sha256).hexdigest()


def verify_hmac(payload: str | bytes, signature: str, secret: str) -> bool:
    expected = hmac_sha256(payload, secret)
    try:
        return hmac.compare_digest(expected, signature)
    except TypeError:
        return False
