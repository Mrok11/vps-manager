"""Protection of saved passwords.

On Windows the password is encrypted with DPAPI (bound to the current user).
On other systems it is base64-encoded and the JSON file gets chmod 600
(there is no portable keyring in the standard library).
"""
from __future__ import annotations

import base64
import sys

_PREFIX_DPAPI = "dpapi:"
_PREFIX_B64 = "b64:"


def _win_crypt(data: bytes, encrypt: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("DPAPI call failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def protect(plain: str) -> str:
    if not plain:
        return ""
    raw = plain.encode("utf-8")
    if sys.platform == "win32":
        try:
            return _PREFIX_DPAPI + base64.b64encode(_win_crypt(raw, True)).decode()
        except Exception:
            pass
    return _PREFIX_B64 + base64.b64encode(raw).decode()


def unprotect(stored: str) -> str:
    if not stored:
        return ""
    try:
        if stored.startswith(_PREFIX_DPAPI):
            return _win_crypt(base64.b64decode(stored[len(_PREFIX_DPAPI):]), False).decode("utf-8")
        if stored.startswith(_PREFIX_B64):
            return base64.b64decode(stored[len(_PREFIX_B64):]).decode("utf-8")
    except Exception:
        return ""
    return stored
