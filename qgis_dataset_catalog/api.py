# SPDX-License-Identifier: GPL-2.0-or-later
"""Asynchronous catalog requests using QGIS's configured network manager."""

import json

from qgis.PyQt.QtCore import QIODevice, QObject, QSaveFile, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest
from qgis.core import QgsNetworkAccessManager


def service_url(value):
    url = QUrl(value)
    if (
        not url.isValid()
        or not url.host()
        or url.userInfo()
        or url.hasFragment()
        or (
            url.scheme() != "https"
            and (url.scheme() != "http" or url.host() != "127.0.0.1")
        )
    ):
        raise ValueError("Use an HTTPS URL or an HTTP URL on 127.0.0.1 for local testing.")
    return url


class Request(QObject):
    finished = pyqtSignal(object, str, int)
    progress = pyqtSignal("qint64", "qint64")
    limit = 8 * 1024 * 1024

    def __init__(self, parent, url, data=None, token=None, destination=None, expected_bytes=None):
        super().__init__(parent)
        self.file = QSaveFile(destination) if destination else None
        self.expected_bytes = expected_bytes
        self.bytes_written = 0
        self.buffer = bytearray()
        self.local_error = ""
        if self.file and not self.file.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(self.file.errorString())

        request = QNetworkRequest(url)
        redirect_policy = QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
        manual_cookies = QNetworkRequest.LoadControl.Manual
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            getattr(redirect_policy, "value", redirect_policy),
        )
        cookie_policy = getattr(manual_cookies, "value", manual_cookies)
        request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute, cookie_policy)
        request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute, cookie_policy)
        request.setTransferTimeout(60_000)
        request.setRawHeader(b"Cache-Control", b"no-store")
        if not destination:
            request.setRawHeader(b"Accept", b"application/json")
        if token:
            request.setRawHeader(b"Authorization", b"Bearer " + token.encode("ascii"))
        manager = QgsNetworkAccessManager.instance()
        if data is None:
            self.reply = manager.get(request)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            self.reply = manager.post(request, json.dumps(data).encode())

        self.reply.readyRead.connect(self.read)
        self.reply.downloadProgress.connect(self.progress)
        self.reply.finished.connect(self.complete)

    def status(self):
        return self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0

    def cancel(self):
        self.local_error = "Canceled."
        self.reply.abort()

    def read(self):
        content = bytes(self.reply.readAll())
        if not content or self.local_error:
            return
        if self.file and 200 <= self.status() < 300:
            written = self.file.write(content)
            if written != len(content):
                self.local_error = self.file.errorString()
                if not self.reply.isFinished():
                    self.reply.abort()
            else:
                self.bytes_written += written
        elif len(self.buffer) + len(content) > self.limit:
            self.local_error = "The service returned a response that is too large."
            if not self.reply.isFinished():
                self.reply.abort()
        else:
            self.buffer.extend(content)

    def complete(self):
        if not self.local_error:
            self.read()
        status = self.status()
        payload = None
        error = self.local_error
        if not error and self.reply.error() != QNetworkReply.NetworkError.NoError:
            error = f"Request failed (HTTP {status})." if status else "Could not reach the catalog service."
        if not error and not 200 <= status < 300:
            error = f"The service returned unexpected HTTP status {status}."
        if self.file:
            if not error and (not self.bytes_written or (
                    self.expected_bytes is not None and self.bytes_written != self.expected_bytes)):
                error = "The download was incomplete. Please try again."
            if error:
                self.file.cancelWriting()
            elif not self.file.commit():
                error = self.file.errorString()
        if self.buffer and not self.local_error:
            try:
                payload = json.loads(self.buffer)
            except (ValueError, UnicodeError):
                if not error:
                    error = "The service returned invalid JSON."
        if error and isinstance(payload, dict) and isinstance(payload.get("message"), str):
            error = payload["message"]
        elif not error and not self.file and not isinstance(payload, dict):
            error = "The service returned an invalid response."
        self.reply.deleteLater()
        self.finished.emit(payload, error, status)
        self.deleteLater()
