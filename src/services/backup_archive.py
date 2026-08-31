"""Authenticated encryption and strict JSON for the backup archive envelope."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import struct
import unicodedata
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from src.services.backup_errors import BackupError

BACKUP_VERSION = 1
MANIFEST_MAX_BYTES = 1 * 1024 * 1024
MAX_ARCHIVE_BYTES = 160 * 1024 * 1024
MAX_PAYLOAD_BYTES = 128 * 1024 * 1024

_MAGIC = b"TROLY-BACKUP\x00\x01\n"
_HEADER_MAX_BYTES = 4_096
_MAX_PASSPHRASE_BYTES = 4_096
_SCRYPT_N = 1 << 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
_NONCE_BYTES = 12


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _no_duplicate_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def strict_json(raw: bytes) -> Any:
    try:
        text = raw.decode("utf-8")
        return json.loads(text, object_pairs_hook=_no_duplicate_object)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as error:
        raise BackupError("Backup có metadata không hợp lệ.") from error


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_passphrase(passphrase: str) -> bytes:
    if not isinstance(passphrase, str):
        raise BackupError("Passphrase backup không hợp lệ.")
    encoded = passphrase.encode("utf-8")
    if len(passphrase) < 12 or not encoded or len(encoded) > _MAX_PASSPHRASE_BYTES:
        raise BackupError("Passphrase backup phải có ít nhất 12 ký tự.")
    if any(unicodedata.category(character) in {"Cc", "Cs"} for character in passphrase):
        raise BackupError("Passphrase backup không hợp lệ.")
    return encoded


def _derive_key(passphrase: bytes, salt: bytes) -> bytes:
    return Scrypt(
        salt=salt,
        length=32,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
    ).derive(passphrase)


def encrypt(plaintext: bytes, passphrase: str) -> bytes:
    if len(plaintext) > MAX_PAYLOAD_BYTES + MANIFEST_MAX_BYTES:
        raise BackupError("Dữ liệu backup vượt giới hạn an toàn.")
    salt = secrets.token_bytes(_SALT_BYTES)
    nonce = secrets.token_bytes(_NONCE_BYTES)
    header = {
        "cipher": "AES-256-GCM",
        "kdf": "scrypt",
        "n": _SCRYPT_N,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "p": _SCRYPT_P,
        "r": _SCRYPT_R,
        "salt": base64.b64encode(salt).decode("ascii"),
        "version": BACKUP_VERSION,
    }
    header_bytes = canonical_json(header)
    prefix = _MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
    ciphertext = AESGCM(_derive_key(validate_passphrase(passphrase), salt)).encrypt(
        nonce,
        plaintext,
        prefix,
    )
    return prefix + ciphertext


def _decode_base64(value: object, expected_bytes: int) -> bytes:
    if not isinstance(value, str):
        raise BackupError("Backup có header không hợp lệ.")
    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as error:
        raise BackupError("Backup có header không hợp lệ.") from error
    if len(decoded) != expected_bytes:
        raise BackupError("Backup có header không hợp lệ.")
    return decoded


def decrypt(container: bytes, passphrase: str) -> bytes:
    minimum_size = len(_MAGIC) + 4 + 1 + 16
    if not minimum_size <= len(container) <= MAX_ARCHIVE_BYTES:
        raise BackupError("File backup có kích thước không hợp lệ.")
    if not container.startswith(_MAGIC):
        raise BackupError("File không phải backup được hỗ trợ.")
    header_length = struct.unpack(
        ">I",
        container[len(_MAGIC) : len(_MAGIC) + 4],
    )[0]
    if not 1 <= header_length <= _HEADER_MAX_BYTES:
        raise BackupError("Backup có header không hợp lệ.")
    header_start = len(_MAGIC) + 4
    header_end = header_start + header_length
    if header_end + 16 > len(container):
        raise BackupError("Backup bị thiếu dữ liệu.")
    header_bytes = container[header_start:header_end]
    header = strict_json(header_bytes)
    if (
        not isinstance(header, dict)
        or set(header)
        != {
            "cipher",
            "kdf",
            "n",
            "nonce",
            "p",
            "r",
            "salt",
            "version",
        }
        or canonical_json(header) != header_bytes
        or header.get("cipher") != "AES-256-GCM"
        or header.get("kdf") != "scrypt"
        or type(header.get("n")) is not int
        or header.get("n") != _SCRYPT_N
        or type(header.get("r")) is not int
        or header.get("r") != _SCRYPT_R
        or type(header.get("p")) is not int
        or header.get("p") != _SCRYPT_P
        or type(header.get("version")) is not int
        or header.get("version") != BACKUP_VERSION
    ):
        raise BackupError("Backup có header không hợp lệ.")
    salt = _decode_base64(header["salt"], _SALT_BYTES)
    nonce = _decode_base64(header["nonce"], _NONCE_BYTES)
    prefix = container[:header_end]
    try:
        return AESGCM(_derive_key(validate_passphrase(passphrase), salt)).decrypt(
            nonce,
            container[header_end:],
            prefix,
        )
    except InvalidTag as error:
        raise BackupError("Sai passphrase hoặc backup đã bị thay đổi.") from error
