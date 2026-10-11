"""Passwords in the system keyring, never in the settings file.

Linux: libsecret through `secret-tool`, with the password on stdin (never in
argv, where any user could read it from /proc). Windows: Credential Manager
through ctypes. Anything else, or a keyring that is missing or locked: the
launcher simply cannot remember passwords, and says so.
"""

from __future__ import annotations

import os
import shutil
import subprocess

SERVICE = "wowlauncher"


class KeyringUnavailable(RuntimeError):
    pass


def available() -> bool:
    if os.name == "nt":
        return True
    return shutil.which("secret-tool") is not None


# --- Linux: secret-tool -------------------------------------------------------

def _attrs(sid: str) -> list[str]:
    return ["service", SERVICE, "server", sid]


def _st_get(sid: str) -> str | None:
    try:
        out = subprocess.run(["secret-tool", "lookup", *_attrs(sid)],
                             capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise KeyringUnavailable(str(exc)) from exc
    # secret-tool exits 1 both for "no such secret" and some failures; an
    # empty answer is treated as "nothing stored".
    return out.stdout if out.returncode == 0 and out.stdout else None


def _st_set(sid: str, label: str, password: str) -> None:
    try:
        out = subprocess.run(["secret-tool", "store", f"--label={label}", *_attrs(sid)],
                             input=password, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise KeyringUnavailable(str(exc)) from exc
    if out.returncode != 0:
        raise KeyringUnavailable(out.stderr.strip() or "secret-tool store failed")


def _st_delete(sid: str) -> None:
    try:
        subprocess.run(["secret-tool", "clear", *_attrs(sid)],
                       capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise KeyringUnavailable(str(exc)) from exc


# --- Windows: Credential Manager ---------------------------------------------

def _win():
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR)]
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    return ctypes, CREDENTIAL, advapi


CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE = 1, 2


def _win_get(sid: str) -> str | None:
    ctypes, CREDENTIAL, advapi = _win()
    pcred = ctypes.POINTER(CREDENTIAL)()
    if not advapi.CredReadW(f"{SERVICE}:{sid}", CRED_TYPE_GENERIC, 0, ctypes.byref(pcred)):
        return None
    try:
        c = pcred.contents
        return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
    finally:
        advapi.CredFree(pcred)


def _win_set(sid: str, label: str, password: str) -> None:
    ctypes, CREDENTIAL, advapi = _win()
    blob = password.encode("utf-16-le")
    c = CREDENTIAL()
    c.Type, c.Persist = CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE
    c.TargetName, c.Comment, c.UserName = f"{SERVICE}:{sid}", label, SERVICE
    c.CredentialBlobSize = len(blob)
    c.CredentialBlob = ctypes.cast(ctypes.create_string_buffer(blob, len(blob)),
                                   ctypes.POINTER(ctypes.c_char))
    if not advapi.CredWriteW(ctypes.byref(c), 0):
        raise KeyringUnavailable(f"CredWrite failed ({ctypes.get_last_error()})")


def _win_delete(sid: str) -> None:
    _, _, advapi = _win()
    advapi.CredDeleteW(f"{SERVICE}:{sid}", CRED_TYPE_GENERIC, 0)


# --- public -------------------------------------------------------------------

def get(sid: str) -> str | None:
    if not available():
        return None
    return _win_get(sid) if os.name == "nt" else _st_get(sid)


def set(sid: str, label: str, password: str) -> None:       # noqa: A001
    if not available():
        raise KeyringUnavailable("no keyring: install libsecret (secret-tool)")
    (_win_set if os.name == "nt" else _st_set)(sid, label, password)


def delete(sid: str) -> None:
    if available():
        (_win_delete if os.name == "nt" else _st_delete)(sid)
