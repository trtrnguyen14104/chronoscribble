import base64
import ctypes
import os
from ctypes import wintypes

from .contracts import AppError


class DataBlob(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(data, decrypt):
    error = AppError(503, "KEY_VAULT_UNAVAILABLE", "Windows could not access the model key.")
    if os.name != "nt":
        raise error
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32")
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    ]
    function.restype = wintypes.BOOL
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, result = DataBlob(len(data), buffer), DataBlob()
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise error
    try:
        return ctypes.string_at(result.data, result.length)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, wintypes.HLOCAL))


def seal(value):
    return base64.b64encode(protect(value.encode("utf-8"), False)).decode("ascii")


def unseal(value):
    try:
        return protect(base64.b64decode(value, validate=True), True).decode("utf-8")
    except ValueError:
        raise AppError(503, "KEY_VAULT_UNAVAILABLE", "Windows could not access the model key.") from None
