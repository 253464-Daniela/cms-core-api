import base64

import pytest

from app.core.crypto import (
    decrypt_secret,
    derive_key,
    encrypt_secret,
    hmac_sha256,
    sha256_hex,
    verify_hmac,
)

MASTER_KEY = "0123456789abcdef" * 4
HMAC_SECRET = "clave-hmac-de-prueba"


def test_should_roundtrip_secret_with_encrypt_and_decrypt():
    plaintext = "secreto de prueba con acentos: áéíóú"

    token = encrypt_secret(plaintext, MASTER_KEY)

    assert token.startswith("v1:")
    assert decrypt_secret(token, MASTER_KEY) == plaintext


def test_should_raise_value_error_when_ciphertext_is_modified():
    token = encrypt_secret("secreto de prueba", MASTER_KEY)
    prefix, encoded = token.split(":", 1)
    raw = bytearray(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    raw[-1] ^= 0x01
    tampered = (
        f"{prefix}:"
        f"{base64.urlsafe_b64encode(bytes(raw)).decode('ascii').rstrip('=')}"
    )

    with pytest.raises(ValueError):
        decrypt_secret(tampered, MASTER_KEY)


def test_should_raise_value_error_for_non_hexadecimal_master_key():
    with pytest.raises(ValueError, match="64 hexadecimal"):
        derive_key("abcd")

    with pytest.raises(ValueError):
        encrypt_secret("secreto de prueba", "clave-no-hexadecimal")


def test_should_verify_hmac_only_for_the_original_payload():
    payload = "payload=abc&nonce=1"
    signature = hmac_sha256(payload, HMAC_SECRET)

    assert verify_hmac(payload, signature, HMAC_SECRET) is True
    assert verify_hmac(payload + "&extra=2", signature, HMAC_SECRET) is False


def test_should_return_deterministic_64_character_sha256():
    value = b"contenido de prueba"

    digest = sha256_hex(value)

    assert len(digest) == 64
    assert digest == sha256_hex(value)
