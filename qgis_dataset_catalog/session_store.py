# SPDX-License-Identifier: GPL-2.0-or-later
"""Protect refresh tokens with the device's credential storage."""

import ctypes as ct
import hashlib
import sys
from threading import Timer


SERVICE_NAME = b"com.lengamaps.qgis"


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


def _bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


def _mac_keychain(account, action, token):
    security = ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
    pointer, string, size, status = ct.c_void_p, ct.c_char_p, ct.c_uint32, ct.c_int32
    find = _bind(
        security, "SecKeychainFindGenericPassword", status,
        pointer, size, string, size, string, ct.POINTER(size), ct.POINTER(pointer), ct.POINTER(pointer),
    )
    identity = (None, len(SERVICE_NAME), SERVICE_NAME, len(account), account.encode("ascii"))
    # errSecItemNotFound is also the expected result after signing out.
    missing = -25300
    if action == "load":
        free = _bind(security, "SecKeychainItemFreeContent", status, pointer, pointer)
        length, data = size(), pointer()
        result = find(*identity, ct.byref(length), ct.byref(data), None)
        try:
            if result == missing:
                return None
            if result:
                raise OSError("The macOS Keychain could not read the saved sign-in.")
            return ct.string_at(data, length.value).decode("ascii") or None
        finally:
            if data:
                free(None, data)

    cf = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    release = _bind(cf, "CFRelease", None, pointer)
    item = pointer()
    result = find(*identity, None, None, ct.byref(item))
    try:
        if result not in (0, missing):
            raise OSError("The macOS Keychain could not find the saved sign-in.")
        if action == "delete":
            if result == missing:
                return None
            delete = _bind(security, "SecKeychainItemDelete", status, pointer)
            result = delete(item)
            if result == missing:
                return None
        else:
            data = token.encode("ascii")
            if result == missing:
                add = _bind(
                    security, "SecKeychainAddGenericPassword", status,
                    pointer, size, string, size, string, size, pointer, ct.POINTER(pointer),
                )
                result = add(*identity, len(data), data, None)
            else:
                modify = _bind(
                    security, "SecKeychainItemModifyAttributesAndData", status, pointer, pointer, size, pointer,
                )
                result = modify(item, None, len(data), data)
        if result:
            raise OSError("The macOS Keychain could not update the saved sign-in.")
    finally:
        if item:
            release(item)
    return None


def _secret_service(account, action, token):
    secret = ct.CDLL("libsecret-1.so.0")
    glib = ct.CDLL("libglib-2.0.so.0")
    gio = ct.CDLL("libgio-2.0.so.0")
    gobject = ct.CDLL("libgobject-2.0.so.0")
    pointer, string, boolean = ct.c_void_p, ct.c_char_p, ct.c_int
    error_pointer = ct.POINTER(pointer)
    new_table = _bind(glib, "g_hash_table_new", pointer, pointer, pointer)
    insert = _bind(glib, "g_hash_table_insert", boolean, pointer, string, string)
    free_table = _bind(glib, "g_hash_table_unref", None, pointer)
    free_error = _bind(glib, "g_error_free", None, pointer)
    new_cancel = _bind(gio, "g_cancellable_new", pointer)
    cancel = _bind(gio, "g_cancellable_cancel", None, pointer)
    unref = _bind(gobject, "g_object_unref", None, pointer)
    free_password = _bind(secret, "secret_password_free", None, pointer)

    # Keep the key and value buffers alive for the duration of the call.
    attributes = ((b"application", SERVICE_NAME), (b"server", account.encode("ascii")))
    table = new_table(ct.cast(glib.g_str_hash, pointer), ct.cast(glib.g_str_equal, pointer))
    cancellable = new_cancel()
    timeout = Timer(8, cancel, (cancellable,))
    timeout.daemon = True
    error = pointer()
    value = None
    try:
        for key, attribute in attributes:
            insert(table, key, attribute)
        timeout.start()
        if action == "save":
            store = _bind(
                secret, "secret_password_storev_sync", boolean,
                pointer, pointer, string, string, string, pointer, error_pointer,
            )
            if not store(
                None, table, None, b"Lenga Maps sign-in", token.encode("ascii"), cancellable, ct.byref(error),
            ):
                raise OSError("The desktop credential store could not save the sign-in.")
        elif action == "delete":
            clear = _bind(
                secret, "secret_password_clearv_sync", boolean, pointer, pointer, pointer, error_pointer,
            )
            clear(None, table, cancellable, ct.byref(error))
        else:
            lookup = _bind(
                secret, "secret_password_lookupv_sync", pointer, pointer, pointer, pointer, error_pointer,
            )
            value = lookup(None, table, cancellable, ct.byref(error))
        if error:
            raise OSError("The desktop credential store is unavailable.")
        return ct.string_at(value).decode("ascii") or None if value else None
    finally:
        timeout.cancel()
        if timeout.ident is not None:
            timeout.join()
        unref(cancellable)
        free_table(table)
        if value:
            free_password(value)
        if error:
            free_error(error)
