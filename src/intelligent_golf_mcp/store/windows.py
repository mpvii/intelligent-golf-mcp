"""Windows Credential Manager backend.

One *generic credential* per club, in the Windows vault: encrypted at rest by
the OS, scoped to the signed-in user, visible under Control Panel ->
Credential Manager -> Windows Credentials, and removed by ``ig_logout`` like any
other stored credential.

``advapi32`` is reached through ``ctypes``, so there is no third-party package
and this module still imports on macOS and Linux — only calling the API needs
Windows. The credential blob is the same JSON the macOS backend stores in the
Keychain, UTF-8 encoded.

The struct below is spelled with fixed-width ``ctypes`` types rather than
``ctypes.wintypes`` ones: ``wintypes.DWORD`` is a C ``unsigned long``, so it is 8
bytes off Windows and only 4 there, which would make the layout correct by
accident on the one platform it is not tested on. ``tests/test_store_windows.py``
pins the offsets.

Windows caps a credential blob at 2560 bytes (``CRED_MAX_CREDENTIAL_BLOB_SIZE``);
a session is a handful of cookies plus a name hint, far below it, and an
oversized one raises rather than being silently truncated.
"""

from __future__ import annotations

import ctypes
import json
import platform

from . import SERVICE, StoreError

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168
MAX_BLOB = 5 * 512  # CRED_MAX_CREDENTIAL_BLOB_SIZE

_DWORD = ctypes.c_uint32
_LPWSTR = ctypes.c_wchar_p
_BOOL = ctypes.c_int32
_PBYTE = ctypes.POINTER(ctypes.c_ubyte)


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", _DWORD), ("dwHighDateTime", _DWORD)]


class _CREDENTIALW(ctypes.Structure):
    """``CREDENTIALW`` from ``wincred.h`` — the layout CredWriteW expects."""

    _fields_ = [
        ("Flags", _DWORD),
        ("Type", _DWORD),
        ("TargetName", _LPWSTR),
        ("Comment", _LPWSTR),
        ("LastWritten", _FILETIME),
        ("CredentialBlobSize", _DWORD),
        ("CredentialBlob", _PBYTE),
        ("Persist", _DWORD),
        ("AttributeCount", _DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", _LPWSTR),
        ("UserName", _LPWSTR),
    ]


class _Api:
    """The four ``advapi32`` credential calls, bound on first use."""

    def __init__(self) -> None:
        if not hasattr(ctypes, "WinDLL"):  # pragma: no cover - platform guard
            raise StoreError("the Windows Credential Manager is only available on Windows")
        dll = ctypes.WinDLL("advapi32", use_last_error=True)
        self._read = dll.CredReadW
        self._read.argtypes = [
            _LPWSTR,
            _DWORD,
            _DWORD,
            ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
        ]
        self._read.restype = _BOOL
        self._write = dll.CredWriteW
        self._write.argtypes = [ctypes.POINTER(_CREDENTIALW), _DWORD]
        self._write.restype = _BOOL
        self._delete = dll.CredDeleteW
        self._delete.argtypes = [_LPWSTR, _DWORD, _DWORD]
        self._delete.restype = _BOOL
        self._free = dll.CredFree
        self._free.argtypes = [ctypes.c_void_p]
        self._free.restype = None

    def read(self, target: str) -> bytes | None:
        ptr = ctypes.POINTER(_CREDENTIALW)()
        if not self._read(target, CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
            if _last_error() == ERROR_NOT_FOUND:
                return None
            raise StoreError(_failure("read", target))
        try:
            credential = ptr.contents
            if not credential.CredentialBlob or not credential.CredentialBlobSize:
                return b""
            return ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
        finally:
            self._free(ptr)

    def write(self, target: str, account: str, payload: bytes) -> None:
        buffer = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
        credential = _CREDENTIALW()
        credential.Type = CRED_TYPE_GENERIC
        credential.TargetName = target
        credential.UserName = account
        credential.Comment = "Intelligent Golf session"
        credential.Persist = CRED_PERSIST_LOCAL_MACHINE
        credential.CredentialBlobSize = len(payload)
        credential.CredentialBlob = ctypes.cast(buffer, _PBYTE)
        try:
            if not self._write(ctypes.byref(credential), 0):
                raise StoreError(_failure("write", target))
        finally:
            ctypes.memset(buffer, 0, len(payload))

    def delete(self, target: str) -> bool:
        if not self._delete(target, CRED_TYPE_GENERIC, 0):
            if _last_error() == ERROR_NOT_FOUND:
                return False
            raise StoreError(_failure("delete", target))
        return True


_api_instance: _Api | None = None


def supported() -> bool:
    return platform.system() == "Windows"


def _api() -> _Api:
    global _api_instance
    if _api_instance is None:
        _api_instance = _Api()
    return _api_instance


def _last_error() -> int:
    return ctypes.get_last_error()


def _failure(action: str, target: str) -> str:
    code = _last_error()
    return f"could not {action} Credential Manager entry {target!r} (Windows error {code})"


def _target(account: str) -> str:
    """Credential Manager keys generic credentials by target name alone."""
    return f"{SERVICE}/{account}"


def load_blob(account: str) -> dict | None:
    """Return the stored session dict for ``account``, or ``None``."""
    raw = _api().read(_target(account))
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def save_blob(account: str, blob: dict) -> None:
    payload = json.dumps(blob, separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_BLOB:
        raise StoreError(
            f"the session is {len(payload)} bytes; Windows credentials stop at {MAX_BLOB}"
        )
    _api().write(_target(account), account, payload)


def delete_blob(account: str) -> bool:
    """Delete the stored session. Returns ``True`` if an item was removed."""
    return _api().delete(_target(account))
