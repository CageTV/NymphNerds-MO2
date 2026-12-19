"""Stores the Nymph Nerds API key in Windows Credential Manager (like MO2 does for Nexus).

Falls back to MO2's per-plugin persistent storage if Credential Manager is unavailable.
"""

from __future__ import annotations

import ctypes
import sys

TARGET = "ModOrganizer2_NymphNerds_APIKEY"

if sys.platform == "win32":
    from ctypes import wintypes

    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    class _CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _CredReadW = _advapi.CredReadW
    _CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.POINTER(ctypes.POINTER(_CREDENTIAL))]
    _CredReadW.restype = wintypes.BOOL
    _CredWriteW = _advapi.CredWriteW
    _CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD]
    _CredWriteW.restype = wintypes.BOOL
    _CredDeleteW = _advapi.CredDeleteW
    _CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _CredDeleteW.restype = wintypes.BOOL
    _CredFree = _advapi.CredFree
    _CredFree.argtypes = [ctypes.c_void_p]


class KeyStore:
    def __init__(self, organizer, plugin_name: str):
        self._organizer = organizer
        self._plugin = plugin_name

    def get(self) -> str:
        if sys.platform == "win32":
            ptr = ctypes.POINTER(_CREDENTIAL)()
            if _CredReadW(TARGET, CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
                try:
                    cred = ptr.contents
                    blob = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
                    return blob.decode("utf-16-le")
                finally:
                    _CredFree(ptr)
        return str(self._organizer.persistent(self._plugin, "api_key", "") or "")

    def set(self, key: str) -> None:
        if sys.platform == "win32":
            blob = key.encode("utf-16-le")
            buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
            cred = _CREDENTIAL()
            cred.Type = CRED_TYPE_GENERIC
            cred.TargetName = TARGET
            cred.CredentialBlobSize = len(blob)
            cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
            cred.Persist = CRED_PERSIST_LOCAL_MACHINE
            cred.UserName = "NymphNerds"
            if _CredWriteW(ctypes.byref(cred), 0):
                self._organizer.setPersistent(self._plugin, "api_key", "")
                return
        self._organizer.setPersistent(self._plugin, "api_key", key)

    def clear(self) -> None:
        if sys.platform == "win32":
            _CredDeleteW(TARGET, CRED_TYPE_GENERIC, 0)
        self._organizer.setPersistent(self._plugin, "api_key", "")
