# SPDX-License-Identifier: GPL-2.0-or-later
import re
import time
from pathlib import Path

from qgis.PyQt.QtCore import Qt, QTimer, QUrl, QUrlQuery
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)
from qgis.core import QgsSettings

from .api import Request, service_url
from .layers import add_layers
from .session_store import SessionStore


DEFAULT_SERVICE = "https://www.lengamaps.com/api/qgis/v1"
SETTINGS = "lenga_maps_qgis"


class CatalogWindow(QDialog):
    def __init__(self, iface):
        super().__init__(iface.mainWindow())
        self.setWindowTitle("Lenga Maps")
        self.resize(800, 610)
        self.iface = iface
        self.settings = QgsSettings()
        self.base = self.settings.value(f"{SETTINGS}/service", DEFAULT_SERVICE, type=str)
        if not self.settings.value(f"{SETTINGS}/production_defaults", False, type=bool):
            if QUrl(self.base).host() == "127.0.0.1":
                self.settings.remove(f"{SETTINGS}/service")
                self.base = DEFAULT_SERVICE
            self.settings.setValue(f"{SETTINGS}/production_defaults", True)
        self.session_store = SessionStore(self.settings)
        self.storage_warning = False
        self.session = {}
        self.info = {}
        self.account = {}
        self.request = None
        self.stopping = False

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.title = QLabel("Lenga Maps")
        font = self.title.font()
        font.setPointSize(font.pointSize() + 5)
        font.setBold(True)
        self.title.setFont(font)
        top.addWidget(self.title, 1)
        self.server_button = self.button("Server settings", self.change_service)
        top.addWidget(self.server_button)
        layout.addLayout(top)

        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.build_auth()
        self.build_catalog()

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        progress = QHBoxLayout()
        self.progress = QProgressBar()
        self.cancel = self.button("Cancel download", self.cancel_download)
        self.progress.hide()
        self.cancel.hide()
        progress.addWidget(self.progress, 1)
        progress.addWidget(self.cancel)
        layout.addLayout(progress)
        QTimer.singleShot(0, self.connect_service)

    @staticmethod
    def button(label, handler):
        button = QPushButton(label)
        button.clicked.connect(handler)
        return button

    def build_auth(self):
        self.auth_page = QWidget()
        self.pages.addWidget(self.auth_page)
        layout = QVBoxLayout(self.auth_page)
        self.auth_hint = QLabel()
        self.auth_hint.setWordWrap(True)
        layout.addWidget(self.auth_hint)

        form = QFormLayout()
        self.email = QLineEdit()
        self.email.setPlaceholderText("you@example.com")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.returnPressed.connect(self.submit_auth)
        form.addRow("Email", self.email)
        form.addRow("Password", self.password)
        self.signup_fields = QWidget()
        signup = QFormLayout(self.signup_fields)
        signup.setContentsMargins(0, 0, 0, 0)
        self.first = QLineEdit()
        self.last = QLineEdit()
        self.country = QComboBox()
        self.country.setEditable(True)
        self.country.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.country.lineEdit().setPlaceholderText("Type or select a country")
        completer = self.country.completer()
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.sector = QComboBox()
        self.terms = QCheckBox("I accept the Terms and Privacy Policy")
        signup.addRow("First name", self.first)
        signup.addRow("Surname", self.last)
        signup.addRow("Country", self.country)
        signup.addRow("Sector", self.sector)
        legal = QHBoxLayout()
        legal.addWidget(self.button("Terms", lambda: self.open_page("terms_path")))
        legal.addWidget(self.button("Privacy Policy", lambda: self.open_page("privacy_path")))
        legal.addStretch()
        signup.addRow(legal)
        signup.addRow(self.terms)
        form.addRow(self.signup_fields)
        layout.addLayout(form)

        actions = QHBoxLayout()
        self.submit = self.button("Sign in", self.submit_auth)
        self.switch = self.button("Create an account", self.toggle_signup)
        self.reconnect = self.button("Retry connection", self.connect_service)
        for button in (self.submit, self.switch, self.reconnect):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.auth_error = QLabel()
        self.auth_error.setTextFormat(Qt.TextFormat.PlainText)
        self.auth_error.setWordWrap(True)
        layout.addWidget(self.auth_error)
        layout.addStretch()
        self.signing_up = False
        self.signup_fields.hide()
        self.submit.setEnabled(False)

    def build_catalog(self):
        self.catalog_page = QWidget()
        self.pages.addWidget(self.catalog_page)
        layout = QVBoxLayout(self.catalog_page)
        account_row = QHBoxLayout()
        self.account_status = QLabel()
        self.account_status.setTextFormat(Qt.TextFormat.PlainText)
        account_row.addWidget(self.account_status, 1)
        self.refresh = self.button("Refresh access", self.refresh_catalog)
        self.checkout = self.button("Get a pass", self.begin_checkout)
        self.logout = self.button("Sign out", self.sign_out)
        for button in (self.refresh, self.checkout, self.logout):
            account_row.addWidget(button)
        layout.addLayout(account_row)

        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        datasets = QVBoxLayout()
        columns.addLayout(datasets, 3)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search datasets")
        self.search.textChanged.connect(self.show_datasets)
        datasets.addWidget(self.search)
        self.dataset_list = QListWidget()
        self.dataset_list.currentItemChanged.connect(self.select_dataset)
        datasets.addWidget(self.dataset_list, 1)

        details = QVBoxLayout()
        columns.addLayout(details, 4)
        self.description = QLabel("Choose a dataset.")
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.description.setWordWrap(True)
        details.addWidget(self.description)
        self.details_button = self.button("Dataset details", self.show_details)
        self.details_button.hide()
        details.addWidget(self.details_button)
        self.region = QComboBox()
        self.region.setAccessibleName("Filter files by country")
        self.region.currentIndexChanged.connect(self.show_files)
        details.addWidget(self.region)
        self.file_list = QListWidget()
        self.file_list.currentItemChanged.connect(self.update_buttons)
        details.addWidget(self.file_list, 1)
        row = QHBoxLayout()
        self.pick = self.button("Use a free pick", self.pick_dataset)
        self.download = self.button("Download and add", self.download_file)
        row.addWidget(self.pick)
        row.addWidget(self.download)
        details.addLayout(row)
        self.datasets = []
        self.files = []
        self.update_buttons()

    def message(self, value):
        self.status.setText(value)

    def connect_service(self):
        self.send("info", self.connected)

    def connected(self, payload):
        if not isinstance(payload.get("countries"), list) or not isinstance(payload.get("sectors"), list):
            self.message("The address did not return a Lenga Maps connection profile.")
            return
        self.info = payload
        self.title.setText(str(payload.get("name", "Lenga Maps")))
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.auth_hint.setText(f"Connected to {service_url(self.base).host()}")
        self.country.clear()
        for country in payload["countries"]:
            if isinstance(country, str):
                self.country.addItem(country, country)
        self.country.setCurrentIndex(-1)
        self.sector.clear()
        self.sector.addItem("Select a sector", "")
        for sector in payload["sectors"]:
            if isinstance(sector, dict) and isinstance(sector.get("value"), str):
                self.sector.addItem(str(sector.get("label", sector["value"])), sector["value"])
        self.checkout.setText(str(payload.get("pass_label", "Get a pass")))
        self.reconnect.hide()
        self.submit.setEnabled(True)
        if not self.session:
            try:
                token = self.session_store.load(self.base)
            except (OSError, UnicodeError):
                token = None
            if token and re.fullmatch(r"[A-Za-z0-9_.-]+", token):
                self.send("refresh", self.signed_in, data={"refresh_token": token})

    def change_service(self):
        if self.session:
            self.message("Sign out before changing the server.")
            return
        value, ok = QInputDialog.getText(self, "Server settings", "QGIS API base URL", text=self.base)
        if not ok:
            return
        try:
            candidate = service_url(value.strip().rstrip("/"))
            if candidate.hasQuery():
                raise ValueError("Use a base URL without query parameters.")
        except ValueError as error:
            self.message(str(error))
            return
        new_base = candidate.toString().rstrip("/")
        if new_base != self.base:
            self.forget_session()
            self.base = new_base
            self.settings.setValue(f"{SETTINGS}/service", self.base)
        self.info = {}
        self.submit.setEnabled(False)
        self.reconnect.show()
        self.auth_hint.clear()
        self.connect_service()

    def open_page(self, key):
        self.open_site_path(self.info.get(key, ""))

    def open_site_path(self, path, *, allow_handoff=False):
        if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or "\\" in path:
            self.message("This page is unavailable.")
            return False
        base = service_url(self.base)
        target = QUrl(path)
        fragment = target.fragment()
        if target.hasFragment() and (not allow_handoff or not re.fullmatch(r"[A-Za-z0-9_-]+", fragment)):
            self.message("The checkout link was invalid.")
            return False
        target.setFragment(None)
        try:
            url = service_url(base.resolved(target).toString())
        except ValueError:
            self.message("This page is unavailable.")
            return False
        if (url.scheme(), url.host(), url.port()) != (base.scheme(), base.host(), base.port()):
            self.message("This page is unavailable.")
            return False
        if fragment:
            url.setFragment(fragment)
        if not QDesktopServices.openUrl(url):
            self.message("Could not open your web browser.")
            return False
        return True

    def begin_checkout(self):
        if self.info.get("checkout_handoff"):
            self.send("checkout", self.checkout_ready, data={}, protected=True)
        elif self.open_site_path(self.info.get("checkout_path", "")):
            self.message("Use Refresh access here after your website pass activates.")

    def checkout_ready(self, payload):
        if self.open_site_path(payload.get("path", ""), allow_handoff=True):
            self.message("Continue in your browser. After your pass activates, click Refresh access.")

    def toggle_signup(self):
        self.auth_error.clear()
        self.signing_up = not self.signing_up
        self.signup_fields.setVisible(self.signing_up)
        self.submit.setText("Create account" if self.signing_up else "Sign in")
        self.switch.setText("Back to sign in" if self.signing_up else "Create an account")

    def submit_auth(self):
        if not self.info:
            return
        self.auth_error.clear()
        email = self.email.text().strip()
        password = self.password.text()
        data = {"email": email, "password": password}
        required = [
            (email, self.email, "Enter your email address."),
            (password, self.password, "Enter your password."),
        ]
        if self.signing_up:
            country_index = self.country.findText(self.country.currentText().strip(), Qt.MatchFlag.MatchFixedString)
            data.update(first_name=self.first.text().strip(), last_name=self.last.text().strip(),
                        country=self.country.itemData(country_index) if country_index >= 0 else None,
                        sector=self.sector.currentData(), accepted_terms=self.terms.isChecked())
            required.extend([
                (len(password) >= 8, self.password, "Use a password with at least 8 characters."),
                (data["first_name"], self.first, "Enter your first name."),
                (data["last_name"], self.last, "Enter your surname."),
                (data["country"], self.country, "Choose a country from the list."),
                (data["sector"], self.sector, "Choose a sector from the list."),
                (data["accepted_terms"], self.terms, "Accept the Terms and Privacy Policy."),
            ])
        for valid, field, message in required:
            if not valid:
                self.auth_error.setText(message)
                field.setFocus()
                return
        self.password.clear()
        self.send("signup" if self.signing_up else "login", self.signed_in, data=data)

    @staticmethod
    def valid_session(payload):
        return (
            isinstance(payload, dict)
            and all(isinstance(payload.get(key), str) and re.fullmatch(r"[A-Za-z0-9_.-]+", payload[key])
                    for key in ("access_token", "refresh_token"))
            and isinstance(payload.get("expires_at"), (int, float))
        )

    def save_session(self, payload):
        if not self.valid_session(payload):
            self.message("The sign-in service returned an invalid session.")
            return False
        self.session = {key: payload[key] for key in ("access_token", "refresh_token", "expires_at")}
        try:
            self.session_store.save(self.base, self.session["refresh_token"])
        except OSError:
            if not self.storage_warning:
                self.iface.messageBar().pushWarning(
                    "Lenga Maps", "Secure sign-in storage is unavailable. You'll stay signed in while QGIS is open."
                )
            self.storage_warning = True
        else:
            self.storage_warning = False
        return True

    def forget_session(self):
        try:
            self.session_store.delete(self.base)
        except OSError:
            return False
        return True

    def signed_in(self, payload):
        if self.save_session(payload):
            self.refresh_catalog()

    def return_to_sign_in(self):
        removed = self.forget_session()
        self.session = {}
        self.account = {}
        self.datasets = []
        self.files = []
        self.show_datasets()
        self.pages.setCurrentWidget(self.auth_page)
        return removed

    def sign_out(self):
        def done(_payload, error, _status):
            removed = self.return_to_sign_in()
            if error and not removed:
                self.message("The saved sign-in could not be removed or revoked. Please sign in and retry.")
            else:
                self.message("Signed out of QGIS. The server could not confirm session revocation." if error else "Signed out.")
        token = self.session.get("access_token", "")
        self.start_request(service_url(f"{self.base}/logout"), done, data={}, token=token)

    def send(self, action, completed, *, data=None, protected=False, query=None, retry=True):
        if self.request or self.stopping:
            return
        if protected and self.session and retry and self.session["expires_at"] < time.time() + 45:
            self.refresh_session(lambda: self.send(action, completed, data=data, protected=True, query=query, retry=False))
            return
        url = service_url(f"{self.base}/{action}")
        if query:
            params = QUrlQuery()
            for key, value in query.items():
                params.addQueryItem(key, value)
            url.setQuery(params)
        token = self.session.get("access_token", "") if protected else ""

        def result(payload, error, status):
            if protected and status == 401 and retry and self.session:
                self.refresh_session(lambda: self.send(action, completed, data=data, protected=True, query=query, retry=False))
                return
            if status == 401 and (protected or action == "refresh"):
                self.return_to_sign_in()
            if error:
                if action == "refresh" and not self.session and status != 401:
                    self.reconnect.show()
                self.message(error if status != 404 or action != "info" else
                             "The QGIS endpoint is unavailable at this address. Check Server settings.")
                return
            completed(payload)

        self.start_request(url, result, data=data, token=token)

    def refresh_session(self, after):
        def refreshed(payload):
            if self.save_session(payload):
                after()
        self.send("refresh", refreshed, data={"refresh_token": self.session["refresh_token"]})

    def start_request(self, url, completed, *, data=None, token="", destination=None, expected_bytes=None):
        try:
            request = Request(self, url, data, token, destination, expected_bytes)
        except OSError as error:
            self.message(str(error))
            return
        self.request = request
        self.pages.setEnabled(False)
        self.server_button.setEnabled(False)
        self.message("Downloading…" if destination else "Contacting the catalog…")

        def finished(payload, error, status):
            self.request = None
            if self.stopping:
                return
            self.pages.setEnabled(True)
            self.server_button.setEnabled(True)
            self.progress.hide()
            self.cancel.hide()
            self.message("")
            completed(payload, error, status)

        request.finished.connect(finished)
        if destination:
            self.progress.setRange(0, 0)
            self.progress.show()
            self.cancel.show()
            request.progress.connect(self.update_progress)

    def refresh_catalog(self):
        self.send("account", self.loaded_account, protected=True)

    def loaded_account(self, payload):
        self.set_account(payload)
        self.send("catalog", self.loaded_catalog, protected=True)

    def set_account(self, payload):
        self.account = payload["account"]
        state = self.account["state"]
        access = (f'{self.account["left"]} free picks left' if state == "free"
                  else f"{state.title()} access")
        self.account_status.setText(f'{self.account["email"]}  ·  {access}')
        self.checkout.setVisible(state == "free")
        self.pages.setCurrentWidget(self.catalog_page)
        self.update_buttons()

    def loaded_catalog(self, payload):
        self.datasets = sorted(payload["datasets"], key=lambda item: item["name"].casefold())
        self.show_datasets()
        if self.current_dataset():
            self.select_dataset()

    def show_datasets(self):
        current = self.current_dataset()
        term = self.search.text().strip().casefold()
        selected = None
        self.dataset_list.blockSignals(True)
        self.dataset_list.clear()
        for dataset in self.datasets:
            if term not in " ".join(dataset.get(key, "") for key in ("name", "category", "description")).casefold():
                continue
            if dataset["id"] in self.account.get("picks", []):
                suffix = "  ·  Free pick"
            elif dataset["id"] not in self.account.get("allowed", []):
                suffix = "  ·  Locked"
            else:
                suffix = ""
            item = QListWidgetItem(dataset["name"] + suffix)
            item.setData(Qt.ItemDataRole.UserRole, dataset)
            self.dataset_list.addItem(item)
            if current and dataset["id"] == current["id"]:
                selected = item
        self.dataset_list.setCurrentItem(selected)
        self.dataset_list.blockSignals(False)
        if selected is None:
            self.select_dataset()

    def current_dataset(self):
        item = self.dataset_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def current_file(self):
        item = self.file_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def show_details(self):
        dataset = self.current_dataset()
        if not dataset:
            return
        facts = [f'{fact["label"]} · {fact["value"]}' for fact in dataset.get("facts", [])]
        text = "\n\n".join(part for part in (
            dataset["description"], "\n".join(facts), dataset.get("note"), dataset.get("source"),
        ) if part)
        dialog = QMessageBox(self)
        dialog.setWindowTitle(dataset["name"])
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(text)
        dialog.exec()

    def select_dataset(self, *_):
        dataset = self.current_dataset()
        self.files = []
        self.region.clear()
        self.show_files()
        self.details_button.setVisible(bool(dataset and (dataset.get("facts") or dataset.get("note"))))
        if not dataset:
            self.description.setText("Choose a dataset.")
            return
        self.description.setText(f'{dataset["description"]}\n{dataset["source"]}')
        self.send("files", self.loaded_files, query={"dataset": dataset["id"]}, protected=True)

    def loaded_files(self, payload):
        self.files = payload["files"]
        self.region.blockSignals(True)
        self.region.clear()
        self.region.addItem("All files", "")
        for country in sorted({file.get("region") or file["country"] for file in self.files}, key=str.casefold):
            self.region.addItem(country, country)
        self.region.blockSignals(False)
        self.show_files()
        if not self.files:
            self.message("No files are currently listed for this dataset.")

    def show_files(self, *_):
        country = self.region.currentData()
        self.file_list.clear()
        for file in self.files:
            if country and country != (file.get("region") or file["country"]):
                continue
            region = file.get("region") or file["country"]
            item = QListWidgetItem(f'{region}  ·  {file["label"]}\n'
                                   f'{file["format"]}  ·  {file["size_mb"]:g} MB')
            item.setToolTip(str(file.get("source", "")))
            item.setData(Qt.ItemDataRole.UserRole, file)
            self.file_list.addItem(item)
        if self.file_list.count() == 1:
            self.file_list.setCurrentRow(0)
        self.update_buttons()

    def update_buttons(self, *_):
        dataset = self.current_dataset()
        allowed = bool(dataset and dataset["id"] in self.account.get("allowed", []))
        self.pick.setEnabled(bool(dataset and self.files and not allowed and dataset.get("pickable")
                                  and self.account.get("state") == "free" and self.account.get("left", 0)))
        file = self.current_file()
        report = file and Path(file["name"]).suffix.lower() == ".pdf"
        self.download.setText("Download PDF" if report else "Download and add")
        self.download.setEnabled(bool(allowed and file))

    def pick_dataset(self):
        dataset = self.current_dataset()
        answer = QMessageBox.question(self, "Confirm free pick",
                                      f'Use one of your three permanent free picks for {dataset["name"]}?')
        if answer != QMessageBox.StandardButton.Yes:
            return

        def picked(payload):
            self.set_account(payload)
            self.show_datasets()
            self.message(f'{dataset["name"]} is now in your free picks.')

        self.send("pick", picked, data={"dataset": dataset["id"]}, protected=True)

    def download_file(self):
        dataset = self.current_dataset()
        file = self.current_file()
        safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", file["name"]).strip(" .")
        if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", safe_name.split(".", 1)[0]):
            safe_name = "_" + safe_name
        if not safe_name or safe_name in (".", ".."):
            self.message("The catalog did not provide a usable file name.")
            return
        folder = self.settings.value(f"{SETTINGS}/last_folder", str(Path.home()), type=str)
        path, _ = QFileDialog.getSaveFileName(self, "Save dataset file", str(Path(folder) / safe_name))
        if path:
            suffix = Path(safe_name).suffix
            if not Path(path).suffix:
                path += suffix
                if Path(path).exists() and QMessageBox.question(
                        self, "Replace existing file?", f"{Path(path).name} already exists. Replace it?"
                ) != QMessageBox.StandardButton.Yes:
                    return
            if Path(path).suffix.lower() != suffix.lower():
                self.message(f"Keep the original file extension ({suffix}).")
                return
            self.settings.setValue(f"{SETTINGS}/last_folder", str(Path(path).parent))
            self.send("download", lambda payload: self.fetch_file(payload, path, dataset["name"]),
                      data={"dataset": dataset["id"], "file": file["id"]}, protected=True)

    def fetch_file(self, payload, path, title):
        sidecar_path = path + ".aux.xml"
        try:
            url = service_url(str(payload.get("download_url", "")))
            sidecar = service_url(payload["sidecar_url"]) if payload.get("sidecar_url") else None
        except ValueError:
            self.message("The catalog returned an invalid download link.")
            return
        if sidecar is None and Path(path).suffix.lower() in {".tif", ".tiff"} and Path(sidecar_path).exists():
            self.message("This filename already has raster metadata. Choose a different filename to keep it separate.")
            return

        def add_download(_payload, error, _status):
            if error:
                self.message(f"Raster saved to {path}. Its classification file failed to download. {error}")
                return
            if Path(path).suffix.lower() == ".pdf":
                self.message(f"Saved report to {path}")
                return
            try:
                count = add_layers(path, title, legend=payload.get('legend'))
            except (OSError, ValueError):
                count = 0
            self.message(f"Added {count} layer(s). Saved to {path}" if count else
                         f"Saved to {path}. QGIS could not open a supported layer in this file.")

        def saved(data, error, status):
            if error:
                self.message(error)
            elif sidecar is not None:
                self.start_request(sidecar, add_download, destination=sidecar_path,
                                   expected_bytes=payload.get("sidecar_bytes"))
            else:
                add_download(data, "", status)

        self.start_request(url, saved, destination=path, expected_bytes=payload.get("bytes"))

    def update_progress(self, received, total):
        if total > 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(100 * received / total))
        else:
            self.progress.setRange(0, 0)

    def cancel_download(self):
        if self.request:
            self.request.cancel()

    def shutdown(self):
        self.stopping = True
        self.password.clear()
        if self.request:
            self.request.cancel()
        self.close()
