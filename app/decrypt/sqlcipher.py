# -*- coding: utf-8 -*-
"""Decrypt WeChat local SQLCipher databases (3.x HMAC-SHA1 / 4.x HMAC-SHA512)."""
import hashlib
import hmac
import os
from typing import Optional, Tuple

from Cryptodome.Cipher import AES

SQLITE_HEADER = b"SQLite format 3\x00"
PAGE_SIZE = 4096
KEY_SIZE = 32
SALT_SIZE = 16

V3_ITER = 64000
V3_RESERVE = 48  # IV 16 + HMAC-SHA1 20 + pad 12
V3_HMAC_SIZE = 20

V4_ITER = 256000
V4_RESERVE = 80  # IV 16 + HMAC-SHA512 64
V4_HMAC_SIZE = 64


def _xor_salt(salt: bytes) -> bytes:
    return bytes(b ^ 0x3A for b in salt)


def _page_no(n: int) -> bytes:
    return n.to_bytes(4, "little")


def _hmac_ok(mac_key: bytes, data: bytes, page_no: int, digest: bytes, sha) -> bool:
    h = hmac.new(mac_key, data, sha)
    h.update(_page_no(page_no))
    return hmac.compare_digest(h.digest(), digest)


def _derive_v3(password: bytes, salt: bytes) -> Tuple[bytes, bytes]:
    enc_key = hashlib.pbkdf2_hmac("sha1", password, salt, V3_ITER, KEY_SIZE)
    mac_key = hashlib.pbkdf2_hmac("sha1", enc_key, _xor_salt(salt), 2, KEY_SIZE)
    return enc_key, mac_key


def _derive_v4(password: bytes, salt: bytes, iterations: int = V4_ITER) -> Tuple[bytes, bytes]:
    enc_key = hashlib.pbkdf2_hmac("sha512", password, salt, iterations, KEY_SIZE)
    mac_key = hashlib.pbkdf2_hmac("sha512", enc_key, _xor_salt(salt), 2, KEY_SIZE)
    return enc_key, mac_key


def _mac_from_raw_v4(enc_key: bytes, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha512", enc_key, _xor_salt(salt), 2, KEY_SIZE)


def _mac_from_raw_v3(enc_key: bytes, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha1", enc_key, _xor_salt(salt), 2, KEY_SIZE)


def is_sqlite(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(16) == SQLITE_HEADER
    except OSError:
        return False


def read_salt(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as f:
            salt = f.read(SALT_SIZE)
        if len(salt) != SALT_SIZE or salt == SQLITE_HEADER[:SALT_SIZE]:
            return None
        return salt
    except OSError:
        return None


def _first_page(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as f:
            page = f.read(PAGE_SIZE)
        if len(page) < PAGE_SIZE:
            return None
        return page
    except OSError:
        return None


def verify_v3(password: bytes, db_path: str, derived: bool = False) -> bool:
    page = _first_page(db_path)
    if not page:
        return False
    salt = page[:SALT_SIZE]
    body = page[SALT_SIZE:]
    enc_key, mac_key = (password, _mac_from_raw_v3(password, salt)) if derived else _derive_v3(password, salt)
    return _hmac_ok(mac_key, body[:-32], 1, body[-32:-12], hashlib.sha1)


def verify_v4(enc_or_pass: bytes, db_path: str, derived: bool = True, iterations: int = V4_ITER) -> bool:
    page = _first_page(db_path)
    if not page:
        return False
    salt = page[:SALT_SIZE]
    if derived:
        enc_key = enc_or_pass
        mac_key = _mac_from_raw_v4(enc_key, salt)
    else:
        enc_key, mac_key = _derive_v4(enc_or_pass, salt, iterations)
    data = page[SALT_SIZE: PAGE_SIZE - V4_HMAC_SIZE]
    digest = page[PAGE_SIZE - V4_HMAC_SIZE:]
    if _hmac_ok(mac_key, data, 1, digest, hashlib.sha512):
        return True
    # some WCDB builds omit the page number
    h = hmac.new(mac_key, data, hashlib.sha512)
    return hmac.compare_digest(h.digest(), digest)


def detect_cipher(key: bytes, db_path: str) -> Optional[str]:
    """Return 'v3' / 'v4-raw' / 'v4-pass' / None."""
    if not key or not os.path.isfile(db_path):
        return None
    if is_sqlite(db_path):
        return "plain"
    if len(key) == KEY_SIZE:
        if verify_v4(key, db_path, derived=True):
            return "v4-raw"
        if verify_v3(key, db_path, derived=False):
            return "v3"
        if verify_v4(key, db_path, derived=False):
            return "v4-pass"
        if verify_v4(key, db_path, derived=False, iterations=V3_ITER):
            return "v4-pass-64k"
    return None


def _decrypt_pages(enc_key: bytes, blob: bytes, reserve: int, first_plain_skip: int = SALT_SIZE) -> bytes:
    pages = [blob[i:i + PAGE_SIZE] for i in range(0, len(blob) - len(blob) % PAGE_SIZE, PAGE_SIZE)]
    if not pages:
        raise ValueError("empty database")
    out = bytearray(SQLITE_HEADER)
    first = pages[0]
    iv = first[-reserve:-reserve + 16]
    cipher = AES.new(enc_key, AES.MODE_CBC, iv)
    out.extend(cipher.decrypt(first[first_plain_skip:-reserve]))
    out.extend(first[-reserve:])
    for page in pages[1:]:
        if len(page) != PAGE_SIZE:
            break
        iv = page[-reserve:-reserve + 16]
        cipher = AES.new(enc_key, AES.MODE_CBC, iv)
        out.extend(cipher.decrypt(page[:-reserve]))
        out.extend(page[-reserve:])
    return bytes(out)


def decrypt_file(key: bytes, db_path: str, out_path: str, cipher: str = "auto") -> Tuple[bool, str]:
    """
    Decrypt one database file.
    key: 32-byte passphrase or already-derived AES key.
    """
    if not os.path.isfile(db_path):
        return False, f"not found: {db_path}"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    if is_sqlite(db_path):
        if os.path.abspath(db_path) != os.path.abspath(out_path):
            with open(db_path, "rb") as src, open(out_path, "wb") as dst:
                dst.write(src.read())
        return True, out_path
    if len(key) != KEY_SIZE:
        return False, "key must be 32 bytes"

    if cipher == "auto":
        cipher = detect_cipher(key, db_path) or ""
    if not cipher:
        return False, f"key mismatch: {db_path}"

    with open(db_path, "rb") as f:
        blob = f.read()
    salt = blob[:SALT_SIZE]

    if cipher == "v3":
        enc_key, _ = _derive_v3(key, salt)
        reserve = V3_RESERVE
    elif cipher == "v4-raw":
        enc_key = key
        reserve = V4_RESERVE
    elif cipher == "v4-pass":
        enc_key, _ = _derive_v4(key, salt, V4_ITER)
        reserve = V4_RESERVE
    elif cipher == "v4-pass-64k":
        enc_key, _ = _derive_v4(key, salt, V3_ITER)
        reserve = V4_RESERVE
    else:
        return False, f"unknown cipher {cipher}"

    try:
        plain = _decrypt_pages(enc_key, blob, reserve)
    except Exception as e:
        return False, str(e)
    if not plain.startswith(SQLITE_HEADER):
        return False, "decrypted header invalid"
    with open(out_path, "wb") as f:
        f.write(plain)
    return True, out_path


def parse_key_hex(text: str) -> Optional[bytes]:
    if not text:
        return None
    text = text.strip().lower().replace("0x", "").replace(" ", "")
    if text.startswith("x'") and text.endswith("'"):
        text = text[2:-1]
    if len(text) < 64:
        return None
    try:
        raw = bytes.fromhex(text[:64])
    except ValueError:
        return None
    return raw if len(raw) == KEY_SIZE else None
