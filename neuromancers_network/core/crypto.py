"""Symmetric encryption for secrets and private content stored in the database.

The key-encryption key (KEK) is derived from ``DJANGO_SECRET_KEY``; rotating
that value makes existing ciphertext unreadable, which is surfaced loudly rather
than silently returning an empty value. Integration secrets can be re-entered;
member-authored content cannot.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet
from cryptography.fernet import InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

PREFIX = "enc:v1:"


class SecretDecryptionError(ImproperlyConfigured):
    """A stored secret could not be decrypted with the configured key."""


def _fernet_key() -> bytes:
    secret = getattr(settings, "SECRET_KEY", "") or ""
    if not secret:
        message = "DJANGO_SECRET_KEY is required to encrypt stored secrets"
        raise ImproperlyConfigured(message)
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def get_fernet() -> Fernet:
    return Fernet(_fernet_key())


def is_encrypted(value: str | None) -> bool:
    if not value:
        return False
    return bool(value) and value.startswith(PREFIX)


def encrypt(value: str | None) -> str | None:
    """Encrypt *value*; empty and already-encrypted values pass through."""
    if not value or is_encrypted(value):
        return value
    token = get_fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{PREFIX}{token}"


def encrypt_content(value: str | None) -> str | None:
    """Encrypt user-authored content, even if it begins with the prefix.

    Unlike :func:`encrypt`, this never treats the input as already-encrypted
    ciphertext. It is intended for member-authored text, not integration
    secrets.
    """
    if not value:
        return value
    token = get_fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{PREFIX}{token}"


def decrypt(value: str | None) -> str | None:
    """Decrypt a prefixed value; plaintext passes through.

    ``EncryptedTextField.to_python`` feeds raw form input through this method,
    so a value that is not ciphertext must be returned unchanged.
    """
    if not value or not is_encrypted(value):
        return value
    token = value[len(PREFIX) :]
    try:
        return get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        message = (
            "Could not decrypt stored encrypted data. DJANGO_SECRET_KEY may have "
            "changed; restore the previous key. Integration secrets can be "
            "re-entered in the Wagtail admin; member-authored content cannot."
        )
        raise SecretDecryptionError(message) from exc
