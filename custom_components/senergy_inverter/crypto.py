"""Thuật toán ký tham số 'sign' và giải mã mật khẩu của cổng cloudinverter.net.

Trích từ bundle frontend công khai của cloudinverter.net:
- Ký request ('sign'): lọc các khóa có giá trị khác rỗng/None/bool, sắp xếp
  tên khóa theo thứ tự Unicode tăng dần, nối dạng "k=v&...&<SIGN_KEY>", rồi
  mã hóa AES-256-CBC (PKCS7) trả về chuỗi Base64.
- Giải mã phản hồi của getEncryptPWD: giải mã AES-128-CBC (PKCS7) ra chuỗi
  Base64 rồi giải mã Base64 lần nữa thành JSON {"username", "password"}.

Trong Home Assistant, dùng thư viện C `cryptography` (đã tích hợp sẵn trong
lõi HA). Có sẵn bản thuần Python dự phòng để chạy kiểm thử độc lập khi không
cài `cryptography`.
"""
from __future__ import annotations

import base64
import json
from typing import Any

# Khóa/IV nhúng trong bundle JS công khai của web cloudinverter.net
_SIGN_KEY = "05469137076236813460585715952089"
_SIGN_IV = "5161557162012237"

_PWD_KEY = "5587391672468425"
_PWD_IV = "7915378420485316"

try:
    from cryptography.hazmat.primitives import padding as _crypto_padding
    from cryptography.hazmat.primitives.ciphers import (
        Cipher as _Cipher,
        algorithms as _algorithms,
        modes as _modes,
    )

    _HAS_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover - chỉ dùng khi test ngoài môi trường HA
    _HAS_CRYPTOGRAPHY = False


# ---------------------------------------------------------------------------
# Bản thuần Python AES-128/256-CBC (PKCS7) dự phòng khi chạy ngoài HA
# ---------------------------------------------------------------------------
_SBOX = (
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
)
_INV_SBOX = tuple(_SBOX.index(i) for i in range(256))
_RCON = (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _xtime(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1)


def _gmul(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        a = _xtime(a)
        b >>= 1
    return p


def _expand_key(key: bytes) -> list[list[int]]:
    nk = len(key) // 4
    nr = nk + 6
    w: list[list[int]] = [list(key[4 * i : 4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = list(w[i - 1])
        if i % nk == 0:
            temp = [_SBOX[b] for b in temp[1:] + temp[:1]]
            temp[0] ^= _RCON[i // nk]
        elif nk > 6 and i % nk == 4:
            temp = [_SBOX[b] for b in temp]
        w.append([w[i - nk][j] ^ temp[j] for j in range(4)])
    return [sum(w[4 * r : 4 * r + 4], []) for r in range(nr + 1)]


def _aes_encrypt_block(block: bytes, rkeys: list[list[int]]) -> bytes:
    s = [block[i] ^ rkeys[0][i] for i in range(16)]
    nr = len(rkeys) - 1
    for r in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [
            s[0], s[5], s[10], s[15],
            s[4], s[9], s[14], s[3],
            s[8], s[13], s[2], s[7],
            s[12], s[1], s[6], s[11],
        ]
        if r < nr:
            out = [0] * 16
            for c in range(0, 16, 4):
                a0, a1, a2, a3 = s[c], s[c + 1], s[c + 2], s[c + 3]
                t = a0 ^ a1 ^ a2 ^ a3
                out[c] = a0 ^ t ^ _xtime(a0 ^ a1)
                out[c + 1] = a1 ^ t ^ _xtime(a1 ^ a2)
                out[c + 2] = a2 ^ t ^ _xtime(a2 ^ a3)
                out[c + 3] = a3 ^ t ^ _xtime(a3 ^ a0)
            s = out
        rk = rkeys[r]
        s = [s[i] ^ rk[i] for i in range(16)]
    return bytes(s)


def _aes_decrypt_block(block: bytes, rkeys: list[list[int]]) -> bytes:
    nr = len(rkeys) - 1
    s = [block[i] ^ rkeys[nr][i] for i in range(16)]
    for r in range(nr - 1, -1, -1):
        s = [
            s[0], s[13], s[10], s[7],
            s[4], s[1], s[14], s[11],
            s[8], s[5], s[2], s[15],
            s[12], s[9], s[6], s[3],
        ]
        s = [_INV_SBOX[b] for b in s]
        rk = rkeys[r]
        s = [s[i] ^ rk[i] for i in range(16)]
        if r > 0:
            out = [0] * 16
            for c in range(0, 16, 4):
                a0, a1, a2, a3 = s[c], s[c + 1], s[c + 2], s[c + 3]
                out[c] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
                out[c + 1] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
                out[c + 2] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
                out[c + 3] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)
            s = out
    return bytes(s)


def _aes_cbc_encrypt(plaintext: bytes, key: bytes, iv: bytes) -> bytes:
    if _HAS_CRYPTOGRAPHY:
        padder = _crypto_padding.PKCS7(128).padder()
        padded = padder.update(plaintext) + padder.finalize()
        encryptor = _Cipher(_algorithms.AES(key), _modes.CBC(iv)).encryptor()
        return encryptor.update(padded) + encryptor.finalize()

    pad_len = 16 - (len(plaintext) % 16)
    padded = plaintext + bytes([pad_len] * pad_len)
    rkeys = _expand_key(key)
    prev = iv
    out = bytearray()
    for i in range(0, len(padded), 16):
        blk = bytes(padded[i + j] ^ prev[j] for j in range(16))
        prev = _aes_encrypt_block(blk, rkeys)
        out.extend(prev)
    return bytes(out)


def _aes_cbc_decrypt(ciphertext: bytes, key: bytes, iv: bytes) -> bytes:
    if _HAS_CRYPTOGRAPHY:
        decryptor = _Cipher(_algorithms.AES(key), _modes.CBC(iv)).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        unpadder = _crypto_padding.PKCS7(128).unpadder()
        return unpadder.update(padded) + unpadder.finalize()

    rkeys = _expand_key(key)
    prev = iv
    out = bytearray()
    for i in range(0, len(ciphertext), 16):
        cblk = ciphertext[i : i + 16]
        dec = _aes_decrypt_block(cblk, rkeys)
        out.extend(dec[j] ^ prev[j] for j in range(16))
        prev = cblk
    pad_len = out[-1]
    if pad_len < 1 or pad_len > 16 or any(b != pad_len for b in out[-pad_len:]):
        raise ValueError("PKCS7 padding không hợp lệ")
    return bytes(out[:-pad_len])


# ---------------------------------------------------------------------------
# API công khai dùng trong api.py
# ---------------------------------------------------------------------------
def generate_sign(params: dict[str, Any]) -> str:
    """Sinh trường 'sign' cho bất kỳ payload nào gửi tới cloudinverter.net."""
    keys = [
        k
        for k, v in params.items()
        if k != "sign" and v is not None and v != "" and not isinstance(v, bool)
    ]
    keys.sort()

    parts: list[str] = []
    for k in keys:
        v = params[k]
        if isinstance(v, (list, tuple)):
            parts.append(f"{k}=Array")
        else:
            parts.append(f"{k}={v}")

    raw = "&".join(parts).strip("&") + f"&{_SIGN_KEY}"
    cipher = _aes_cbc_encrypt(
        raw.encode("utf-8"),
        _SIGN_KEY.encode("utf-8"),
        _SIGN_IV.encode("utf-8"),
    )
    return base64.b64encode(cipher).decode("ascii")


def decrypt_member_password(encrypted_b64: str) -> tuple[str, str]:
    """Giải mã phản hồi từ endpoint getEncryptPWD thành (username, password)."""
    if not encrypted_b64:
        raise ValueError("Chuỗi mật khẩu mã hóa rỗng")
    cipher = base64.b64decode(encrypted_b64)
    inner_b64 = _aes_cbc_decrypt(
        cipher,
        _PWD_KEY.encode("utf-8"),
        _PWD_IV.encode("utf-8"),
    ).decode("utf-8")
    payload = json.loads(base64.b64decode(inner_b64).decode("utf-8"))
    username = str(payload["username"])
    password = str(payload["password"]).replace("\\", "", 1)
    return username, password
