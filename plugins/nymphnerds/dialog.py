"""Nymph Nerds account / options window, laid out like MO2's Settings > Nexus tab."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

if TYPE_CHECKING:
    from .plugin import NymphNerdsPlugin


class NymphNerdsDialog(QDialog):
    def __init__(self, plugin: "NymphNerdsPlugin", parent: QWidget | None = None):
        super().__init__(parent)
        self._plugin = plugin
        self.setWindowTitle("Nymph Nerds")
        self.setMinimumWidth(720)

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        root.addLayout(top)

        # Account ---------------------------------------------------------
        account_box = QGroupBox("Nymph Nerds Account")
        form = QFormLayout(account_box)
        self.user_id = QLabel("N/A")
        self.user_name = QLabel("N/A")
        self.user_role = QLabel("N/A")
        for w in (self.user_id, self.user_name, self.user_role):
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("User ID:", self.user_id)
        form.addRow("Name:", self.user_name)
        form.addRow("Account:", self.user_role)
        top.addWidget(account_box, 1)

        # Link status -----------------------------------------------------
        status_box = QGroupBox("Links")
        status_form = QFormLayout(status_box)
        self.assoc_label = QLabel()
        self.pipe_label = QLabel()
        status_form.addRow("Mod Manager links:", self.assoc_label)
        status_form.addRow("Listening:", self.pipe_label)
        top.addWidget(status_box, 1)

        # Connection ------------------------------------------------------
        conn_box = QGroupBox("Nymph Nerds Connection")
        conn = QHBoxLayout(conn_box)
        buttons = QVBoxLayout()
        self.btn_connect = QPushButton("Sign in to Nymph Nerds")
        self.btn_manual = QPushButton("Enter API Key Manually")
        self.btn_disconnect = QPushButton("Sign out")
        for b in (self.btn_connect, self.btn_manual, self.btn_disconnect):
            buttons.addWidget(b)
        buttons.addStretch(1)
        conn.addLayout(buttons)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        conn.addWidget(self.log, 1)
        root.addWidget(conn_box)

        # Options ---------------------------------------------------------
        opt_box = QGroupBox("Options")
        grid = QGridLayout(opt_box)
        self.chk_autoinstall = QCheckBox("Install mods automatically after download")
        self.chk_updates = QCheckBox("Check Nymph Nerds mods for updates when MO2 starts")
        self.btn_associate = QPushButton('Associate with "Mod Manager Download" links')
        self.btn_check = QPushButton("Check for updates now")
        grid.addWidget(self.chk_autoinstall, 0, 0)
        grid.addWidget(self.chk_updates, 1, 0)
        grid.addWidget(self.btn_associate, 0, 1)
        grid.addWidget(self.btn_check, 1, 1)
        root.addWidget(opt_box)

        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        root.addWidget(close)

        self.btn_connect.clicked.connect(self._connect)
        self.btn_manual.clicked.connect(self._manual)
        self.btn_disconnect.clicked.connect(self._disconnect)
        self.btn_associate.clicked.connect(self._associate)
        self.btn_check.clicked.connect(lambda: self._plugin.check_updates(interactive=True))
        self.chk_autoinstall.toggled.connect(lambda v: self._plugin.set_option("auto_install", v))
        self.chk_updates.toggled.connect(lambda v: self._plugin.set_option("check_updates_on_start", v))

        self.chk_autoinstall.setChecked(bool(plugin.option("auto_install")))
        self.chk_updates.setChecked(bool(plugin.option("check_updates_on_start")))

        plugin.account_changed.connect(self.refresh)
        plugin.log_line.connect(self.append_log)
        self.finished.connect(self._detach)
        self.refresh()

    # ---------------------------------------------------------------------
    def _detach(self) -> None:
        try:
            self._plugin.account_changed.disconnect(self.refresh)
            self._plugin.log_line.disconnect(self.append_log)
        except TypeError:
            pass

    def append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def refresh(self) -> None:
        user = self._plugin.user
        connected = user is not None
        self.user_id.setText(str(user.get("user_id", "N/A")) if user else "N/A")
        self.user_name.setText(str(user.get("name", "N/A")) if user else "N/A")
        self.user_role.setText(str(user.get("role", "Member")) if user else "N/A")
        self.btn_connect.setEnabled(not connected and not self._plugin.sso_running)
        self.btn_manual.setEnabled(not connected)
        self.btn_disconnect.setEnabled(connected or self._plugin.has_key())
        self.btn_check.setEnabled(connected)
        if not self.log.toPlainText():
            self.log.setPlainText("Signed in." if connected else "Not signed in.")

        assoc = self._plugin.association_state()
        self.assoc_label.setText(assoc)
        self.pipe_label.setText("Yes" if self._plugin.listening() else
                                "No (another MO2 instance has the links)")

    def _connect(self) -> None:
        self._plugin.open_login()
        self.refresh()

    def _manual(self) -> None:
        key, ok = QInputDialog.getText(self, "Nymph Nerds API Key",
                                       "Paste your API key from your nymphnerds.com account page:",
                                       QLineEdit.EchoMode.Password)
        if ok and key.strip():
            self._plugin.set_api_key(key.strip())

    def _disconnect(self) -> None:
        self._plugin.disconnect_account()

    def _associate(self) -> None:
        try:
            self._plugin.associate_links()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Nymph Nerds", f"Could not associate links:\n{exc}")
        else:
            QMessageBox.information(self, "Nymph Nerds",
                                    '"Mod Manager Download" links on nymphnerds.com will now open in this MO2.')
        self.refresh()
