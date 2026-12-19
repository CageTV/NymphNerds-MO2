"""Sign-in window: email/username + password, exchanged once for an API key."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

if TYPE_CHECKING:
    from .plugin import NymphNerdsPlugin


class LoginDialog(QDialog):
    def __init__(self, plugin: "NymphNerdsPlugin", parent: QWidget | None = None, reason: str = ""):
        super().__init__(parent)
        self._plugin = plugin
        self.setWindowTitle("Sign in to Nymph Nerds")
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        if reason:
            intro = QLabel(reason)
            intro.setWordWrap(True)
            root.addWidget(intro)

        form = QFormLayout()
        self.login = QLineEdit()
        self.login.setPlaceholderText("Email or username")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Password")
        form.addRow("Account:", self.login)
        form.addRow("Password:", self.password)
        root.addLayout(form)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        site = plugin.site_url()
        links = QLabel(f'<a href="{site}/account/register.php">Create an account</a> &nbsp;·&nbsp; '
                       f'<a href="{site}/account/forgot.php">Forgot password or locked out?</a>')
        links.setOpenExternalLinks(True)
        links.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        root.addWidget(links)

        row = QHBoxLayout()
        self.btn_browser = QPushButton("Sign in with browser")
        self.btn_cancel = QPushButton("Cancel")
        self.btn_login = QPushButton("Sign in")
        self.btn_login.setDefault(True)
        row.addWidget(self.btn_browser)
        row.addStretch(1)
        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_login)
        root.addLayout(row)

        self.btn_login.clicked.connect(self._submit)
        self.password.returnPressed.connect(self._submit)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_browser.clicked.connect(self._browser)

        last = plugin.last_login_name()
        if last:
            self.login.setText(last)
            self.password.setFocus()

    def _busy(self, busy: bool) -> None:
        for w in (self.login, self.password, self.btn_login, self.btn_browser):
            w.setEnabled(not busy)

    def _submit(self) -> None:
        login = self.login.text().strip()
        password = self.password.text()
        if not login or not password:
            self.status.setText("Enter your email or username and your password.")
            return
        self._busy(True)
        self.status.setText("Signing in...")
        self._plugin.login_with_password(login, password, self._done)

    def _done(self, ok: bool, message: str) -> None:
        self.password.clear()
        self._busy(False)
        if ok:
            self.accept()
        else:
            self.status.setText(f'<span style="color:#e07a5f">{message}</span>')
            self.password.setFocus()

    def _browser(self) -> None:
        self._plugin.start_sso()
        self.accept()
