# SPDX-License-Identifier: GPL-2.0-or-later
"""Protect refresh tokens with the device's credential storage."""

import hashlib
import shutil
import subprocess
import sys


class SessionStore:
    def __init__(self, settings):
        self.settings = settings

    def load(self, base):
        return self._run(base, "load")

    def save(self, base, token):
        self._run(base, "save", token)

    def delete(self, base):
        self._run(base, "delete")

    def _run(self, base, action, token=None):
        account = hashlib.sha256(base.encode()).hexdigest()
        if sys.platform == "win32":
            key = f"lenga_maps_qgis/protected_session/{account}"
            if action == "delete":
                self.settings.remove(key)
            elif action == "save":
                from qgis.PyQt.QtCore import QByteArray

                self.settings.setValue(key, QByteArray(_windows_protect(token.encode("ascii"), True)))
                self.settings.sync()
            else:
                ciphertext = self.settings.value(key, None)
                if ciphertext:
                    return _windows_protect(bytes(ciphertext), False).decode("ascii")
            return None
        if sys.platform == "darwin":
            return _mac_keychain(account, action, token)
        return _secret_service(account, action, token)


def _windows_protect(data, encrypt):
    import ctypes as ct
    from ctypes import wintypes as win

    class Blob(ct.Structure):
        _fields_ = [("cbData", win.DWORD), ("pbData", ct.POINTER(ct.c_ubyte))]

    raw = (ct.c_ubyte * len(data)).from_buffer_copy(data)
    source, result = Blob(len(data), raw), Blob()
    crypt32 = ct.WinDLL("crypt32", use_last_error=True)
    function = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    function.argtypes = [
        ct.POINTER(Blob), ct.c_void_p, ct.POINTER(Blob), ct.c_void_p, ct.c_void_p,
        win.DWORD, ct.POINTER(Blob),
    ]
    function.restype = win.BOOL
    # CRYPTPROTECT_UI_FORBIDDEN prevents Windows displaying a password prompt.
    if not function(ct.byref(source), None, None, None, None, 1, ct.byref(result)):
        raise ct.WinError(ct.get_last_error())
    kernel32 = ct.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ct.c_void_p]
    kernel32.LocalFree.restype = ct.c_void_p
    try:
        return ct.string_at(result.pbData, result.cbData)
    finally:
        kernel32.LocalFree(result.pbData)


def _command(args, *, input_text=None):
    try:
        return subprocess.run(args, input=input_text, capture_output=True, text=True, timeout=8)
    except subprocess.SubprocessError as error:
        raise OSError("The device credential store did not respond.") from error


def _mac_keychain(account, action, token):
    args = ["-s", "com.lengamaps.qgis", "-a", account]
    if action == "save":
        # Interactive mode takes the token over stdin, keeping it out of argv.
        command = " ".join(["add-generic-password", "-U", *args, "-w", token])
        result = _command(["/usr/bin/security", "-i"], input_text=command + "\n")
        if result.returncode or "SecKeychain" in result.stderr or _mac_keychain(account, "load", None) != token:
            raise OSError("The macOS Keychain could not save the sign-in.")
        return None
    operation = "find-generic-password" if action == "load" else "delete-generic-password"
    result = _command(["/usr/bin/security", operation, *args, *(["-w"] if action == "load" else [])])
    if result.returncode == 44:
        return None
    if result.returncode:
        raise OSError("The macOS Keychain is unavailable.")
    return result.stdout.strip() or None if action == "load" else None


def _secret_service(account, action, token):
    program = shutil.which("secret-tool")
    if not program:
        raise OSError("This system has no available Secret Service helper.")
    attributes = ["application", "com.lengamaps.qgis", "server", account]
    if action == "save":
        result = _command([program, "store", "--label=Lenga Maps sign-in", *attributes], input_text=token)
    else:
        operation = "lookup" if action == "load" else "clear"
        result = _command([program, operation, *attributes])
        if result.returncode == 1 and not result.stderr.strip():
            return None
    if result.returncode:
        raise OSError("The desktop credential store is unavailable.")
    return result.stdout.strip() or None if action == "load" else None
