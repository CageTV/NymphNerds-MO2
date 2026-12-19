"""Nymph Nerds integration for Mod Organizer 2.

- Receives nymphnerds:// "Mod Manager Download" links (via NymphHandler.exe + named pipe)
- Signs in to a nymphnerds.com account (browser connect or manual API key)
- Resolves the link through the site API and downloads it with MO2's download manager
- Writes mod name / version / page into the download's .meta, and into the mod after install
- Checks installed Nymph Nerds mods for newer versions (MO2's normal update arrow)
"""

from __future__ import annotations

import logging
import os
import socket
import uuid
import webbrowser
from collections import defaultdict

import mobase
from PyQt6.QtCore import QObject, QSettings, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QMainWindow, QMessageBox

from . import association, tasks
from .api import DEFAULT_API_BASE, ApiError, NymphApi
from .credentials import KeyStore
from .ipc import LinkServer
from .links import LinkError, parse_link

PLUGIN_NAME = "Nymph Nerds"
VERSION = (0, 2, 2)
SSO_POLL_MS = 2000
SSO_TIMEOUT_MS = 5 * 60 * 1000
META_PREFIX = "nymphnerds"
# MO2 stores the file category as a number in the .meta (shown as "Main", "Optional", ...)
FILE_CATEGORIES = {"MAIN": 1, "UPDATE": 2, "OPTIONAL": 3, "OLD_VERSION": 4, "MISCELLANEOUS": 5}

log = logging.getLogger("nymphnerds")


class _Signals(QObject):
    account_changed = pyqtSignal()
    log_line = pyqtSignal(str)


class NymphNerdsPlugin(mobase.IPluginTool):
    def __init__(self):
        super().__init__()
        self._organizer: mobase.IOrganizer | None = None
        self._signals: _Signals | None = None
        self._keys: KeyStore | None = None
        self._server: LinkServer | None = None
        self._main_window: QMainWindow | None = None
        self.user: dict | None = None
        self._pending: dict[int, dict] = {}
        self._sso_state = ""
        self._sso_timer: QTimer | None = None
        self._sso_elapsed = 0
        self.sso_running = False
        self._waiting_link = ""
        self._login_open = False

    # == IPlugin ==========================================================
    def name(self) -> str:
        return PLUGIN_NAME

    def localizedName(self) -> str:
        return PLUGIN_NAME

    def author(self) -> str:
        return "Julio005 (bfam_cage) - Nymphs Nerds"

    def description(self) -> str:
        return ('Handles "Mod Manager Download" links from nymphnerds.com, '
                "signs in to your Nymph Nerds account and checks your Nymph Nerds mods for updates.")

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(*VERSION, mobase.ReleaseType.BETA)

    def settings(self) -> list[mobase.PluginSetting]:
        return [
            mobase.PluginSetting("api_base", "Nymph Nerds API address (change only for testing)",
                                 DEFAULT_API_BASE),
            mobase.PluginSetting("auto_install", "Install mods automatically after download", False),
            mobase.PluginSetting("check_updates_on_start",
                                 "Check Nymph Nerds mods for updates when MO2 starts", True),
        ]

    def init(self, organizer: mobase.IOrganizer) -> bool:
        self._organizer = organizer
        tasks.init()
        self._signals = _Signals()
        self.account_changed = self._signals.account_changed
        self.log_line = self._signals.log_line
        self._keys = KeyStore(organizer, PLUGIN_NAME)
        # 0.1.x saved the pre-release API address in MO2's settings; move it to the live one
        if str(organizer.pluginSetting(PLUGIN_NAME, "api_base") or "").rstrip("/") in (
                "https://nymphnerds.com/api/v1", ""):
            organizer.setPluginSetting(PLUGIN_NAME, "api_base", DEFAULT_API_BASE)

        self._server = LinkServer(self.handle_link)
        if not self._server.start():
            log.warning("Nymph Nerds: link pipe is owned by another MO2 instance")

        dm = organizer.downloadManager()
        dm.onDownloadComplete(self._on_download_complete)
        dm.onDownloadFailed(self._on_download_failed)
        organizer.modList().onModInstalled(self._on_mod_installed)
        organizer.onUserInterfaceInitialized(self._on_ui_ready)
        return True

    # == IPluginTool ======================================================
    def displayName(self) -> str:
        return "Nymph Nerds"

    def tooltip(self) -> str:
        return "Nymph Nerds account, Mod Manager Download links and update checks"

    def icon(self) -> QIcon:
        path = os.path.join(os.path.dirname(__file__), "icon.png")
        return QIcon(path) if os.path.isfile(path) else QIcon()

    def display(self) -> None:
        from .dialog import NymphNerdsDialog
        dlg = NymphNerdsDialog(self, self._parentWidget())
        dlg.exec()

    # == options / account ================================================
    def option(self, key: str):
        return self._organizer.pluginSetting(PLUGIN_NAME, key)

    def set_option(self, key: str, value) -> None:
        self._organizer.setPluginSetting(PLUGIN_NAME, key, value)

    def _api(self) -> NymphApi:
        app = self._organizer.appVersion().canonicalString()
        return NymphApi(str(self.option("api_base") or DEFAULT_API_BASE),
                        self._keys.get(),
                        user_agent=f"NymphNerdsMO2/{'.'.join(map(str, VERSION))} (ModOrganizer {app})")

    def site_url(self) -> str:
        base = str(self.option("api_base") or DEFAULT_API_BASE).rstrip("/")
        return base.split("/api/", 1)[0]

    def has_key(self) -> bool:
        return bool(self._keys.get())

    def listening(self) -> bool:
        return bool(self._server and self._server.is_listening())

    def _say(self, text: str) -> None:
        log.info("Nymph Nerds: %s", text)
        self._signals.log_line.emit(text)

    def validate_account(self, quiet: bool = False) -> None:
        if not self.has_key():
            self.user = None
            self.account_changed.emit()
            return
        api = self._api()

        def done(user, err):
            if err:
                if isinstance(err, ApiError) and err.status in (401, 403):
                    self.user = None
                    self._say("Your Nymph Nerds API key was rejected. Please connect again.")
                else:
                    self._say(f"Could not check your account: {err}")
            else:
                self.user = user if isinstance(user, dict) else None
                if not quiet:
                    self._say(f"Signed in as {self.user.get('name', '?')}." if self.user else "Signed in.")
                self._resume_waiting_link()
            self.account_changed.emit()

        tasks.run(api.validate, done)

    def last_login_name(self) -> str:
        return str(self._organizer.persistent(PLUGIN_NAME, "last_login", "") or "")

    def login_with_password(self, login: str, password: str, callback) -> None:
        """Exchange email/username + password for an API key. Only the key is kept."""
        api = self._api()
        device = f"Mod Organizer 2 on {socket.gethostname()}"

        def done(result, err):
            if err:
                if isinstance(err, ApiError) and err.status in (404, 405, 501):
                    msg = (f"{self.site_url()} doesn't support signing in from MO2 yet "
                           f"(the API at {self.option('api_base')} was not found).")
                else:
                    # the site's own message (wrong password, locked, unverified, too many tries...)
                    msg = str(err).split(" (HTTP ")[0]
                self._say(f"Sign-in failed: {msg}")
                callback(False, msg)
                return
            key, user = result
            self._keys.set(key)
            self._organizer.setPersistent(PLUGIN_NAME, "last_login", login)
            callback(True, "")
            if user:
                self.user = user
                self._say(f"Signed in as {user.get('name', login)}.")
                self.account_changed.emit()
                self._resume_waiting_link()
            else:
                self.validate_account()

        tasks.run(lambda: api.login(login, password, device), done)

    def open_login(self, reason: str = "") -> bool:
        if self._login_open:
            return False
        from .login_dialog import LoginDialog
        self._login_open = True
        try:
            dlg = LoginDialog(self, self._main_window or self._parentWidget(), reason)
            return dlg.exec() == LoginDialog.DialogCode.Accepted
        finally:
            self._login_open = False

    def _resume_waiting_link(self) -> None:
        link, self._waiting_link = self._waiting_link, ""
        if link and self.has_key():
            QTimer.singleShot(0, lambda: self.handle_link(link))

    def set_api_key(self, key: str) -> None:
        self._keys.set(key)
        self._say("Checking API key...")
        self.validate_account()

    def disconnect_account(self) -> None:
        self._keys.clear()
        self.user = None
        self._stop_sso()
        self._say("Signed out of Nymph Nerds.")
        self.account_changed.emit()

    def start_sso(self) -> None:
        """Open nymphnerds.com in the browser; the site hands back an API key for this state."""
        self._sso_state = uuid.uuid4().hex
        url = f"{self.site_url()}/account/mo2_connect.php?state={self._sso_state}"
        webbrowser.open(url)
        self._say("Approve Mod Organizer 2 in your browser to finish connecting...")
        self.sso_running = True
        self._sso_elapsed = 0
        self._sso_timer = QTimer()
        self._sso_timer.timeout.connect(self._poll_sso)
        self._sso_timer.start(SSO_POLL_MS)
        self.account_changed.emit()

    def _poll_sso(self) -> None:
        self._sso_elapsed += SSO_POLL_MS
        if self._sso_elapsed > SSO_TIMEOUT_MS:
            self._stop_sso()
            self._say("Timed out waiting for the browser. Try again or enter your API key manually.")
            return
        state = self._sso_state
        api = self._api()

        def done(key, err):
            if not self.sso_running or state != self._sso_state:
                return
            if err:
                if not (isinstance(err, ApiError) and err.status in (202, 404)):
                    log.debug("Nymph Nerds SSO poll: %s", err)
                return
            if key:
                self._stop_sso()
                self.set_api_key(key)

        tasks.run(lambda: api.sso_poll(state), done)

    def _stop_sso(self) -> None:
        if self._sso_timer:
            self._sso_timer.stop()
            self._sso_timer = None
        self.sso_running = False
        self._sso_state = ""

    def association_state(self) -> str:
        if not os.path.isfile(association.handler_path()):
            return "NymphHandler.exe missing"
        return "Associated with this MO2" if association.is_associated() else "Not associated"

    def associate_links(self) -> None:
        association.associate()
        self._say('Associated "Mod Manager Download" links with this MO2.')

    # == startup ==========================================================
    def _on_ui_ready(self, window: QMainWindow) -> None:
        self._main_window = window
        if self.has_key():
            self.validate_account(quiet=True)
            if self.option("check_updates_on_start"):
                QTimer.singleShot(4000, lambda: self.check_updates(interactive=False))
        if (os.path.isfile(association.handler_path()) and not association.current_command()
                and not self._organizer.persistent(PLUGIN_NAME, "asked_association", False)):
            self._organizer.setPersistent(PLUGIN_NAME, "asked_association", True)
            answer = QMessageBox.question(
                window, "Nymph Nerds",
                'Let this MO2 handle "Mod Manager Download" links from nymphnerds.com?')
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    self.associate_links()
                except Exception as exc:  # noqa: BLE001
                    QMessageBox.warning(window, "Nymph Nerds", f"Could not associate links:\n{exc}")

    # == link handling ====================================================
    def handle_link(self, text: str) -> str | None:
        """Called on the UI thread for each link from NymphHandler. Returns an error or None."""
        try:
            link = parse_link(text)
        except LinkError as exc:
            self._say(str(exc))
            return str(exc)

        game = self._organizer.managedGame()
        managed = (game.gameNexusName() or game.gameShortName()).lower() if game else ""
        if managed and link.game != managed:
            msg = (f"This download is for '{link.game}', but this MO2 instance manages '{managed}'.")
            self._warn(msg)
            return msg
        if not self.has_key() and not link.key:
            # Ask for the account now; the download continues once signed in.
            self._waiting_link = link.raw
            self._raise_window()
            QTimer.singleShot(0, lambda: self.open_login(
                "Sign in to your Nymph Nerds account to download this mod. "
                "The download starts as soon as you are signed in."))
            return None

        self._raise_window()
        self._say(f"Resolving mod {link.mod_id}: {link.file}...")
        api = self._api()

        def work():
            mod = api.mod_info(link.game, link.mod_id)
            file = api.file_info(link.game, link.mod_id, link.file)
            urls = api.download_links(link.game, link.mod_id, link.file, link.key, link.expires)
            return mod, file, urls

        def done(result, err):
            if err:
                self._warn(f"Could not start the download:\n{err}")
                return
            mod, file, urls = result
            info = {
                "game": link.game,
                "mod_id": link.mod_id,
                "file": link.file,
                "mod_name": str(mod.get("name") or f"Nymph Nerds mod {link.mod_id}"),
                "mod_version": str(mod.get("version") or ""),
                "mod_url": str(mod.get("url") or f"{self.site_url()}/mods/"),
                "summary": str(mod.get("summary") or ""),
                "category": str(mod.get("category") or ""),
                "file_name": str(file.get("file_name") or link.file),
                "file_title": str(file.get("name") or ""),
                "file_version": str(file.get("version") or mod.get("version") or ""),
                "file_category": str(file.get("category") or "MAIN"),
            }
            dl_id = self._organizer.downloadManager().startDownloadURLs(urls)
            self._pending[dl_id] = info
            self._say(f"Downloading {info['mod_name']} {info['file_version']}".rstrip())

        tasks.run(work, done)
        return None

    def _raise_window(self) -> None:
        w = self._main_window
        if w is not None:
            if w.isMinimized():
                w.showNormal()
            w.raise_()
            w.activateWindow()

    def _warn(self, msg: str) -> None:
        self._say(msg)
        QMessageBox.warning(self._main_window or self._parentWidget(), "Nymph Nerds", msg)

    # == downloads ========================================================
    def _match_pending(self, dl_id: int) -> tuple[int, dict] | None:
        path = self._organizer.downloadManager().downloadPath(dl_id)
        base = os.path.basename(path).lower()
        info = self._pending.get(dl_id)
        if info and (not info["file_name"] or info["file_name"].lower() == base):
            return dl_id, info
        # download ids are list positions in MO2 and can shift; fall back to file name
        for key, candidate in self._pending.items():
            if candidate["file_name"] and candidate["file_name"].lower() == base:
                return key, candidate
        if info and len(self._pending) == 1:
            return dl_id, info
        return None

    def _on_download_failed(self, dl_id: int) -> None:
        if dl_id in self._pending:
            info = self._pending.pop(dl_id)
            self._say(f"Download failed: {info['mod_name']}")

    def _on_download_complete(self, dl_id: int) -> None:
        match = self._match_pending(dl_id)
        if not match:
            return
        key, info = match
        del self._pending[key]
        path = self._organizer.downloadManager().downloadPath(dl_id)
        # MO2 writes its own .meta when the download finishes; add ours just after.
        QTimer.singleShot(750, lambda: self._finish_download(path, info))

    def _finish_download(self, path: str, info: dict) -> None:
        meta = QSettings(path + ".meta", QSettings.Format.IniFormat)
        game = self._organizer.managedGame()
        meta.setValue("gameName", game.gameShortName() if game else info["game"])
        meta.setValue("modID", 0)        # 0 keeps MO2 from querying Nexus for this file
        meta.setValue("fileID", 0)
        meta.setValue("repository", "NymphNerds")
        meta.setValue("url", info["mod_url"])
        title = info["file_title"]
        if not title or title == info["file_name"]:   # site files have no separate title: "CS Water Mod 1.5.3" like Nexus
            title = f"{info['mod_name']} {info['file_version']}".strip()
        meta.setValue("name", title)
        meta.setValue("modName", info["mod_name"])
        meta.setValue("description", info["summary"])
        meta.setValue("version", info["file_version"])
        meta.setValue("newestVersion", info["mod_version"] or info["file_version"])
        meta.setValue("fileCategory", FILE_CATEGORIES.get(info["file_category"].upper(), 1))
        meta.setValue(f"{META_PREFIX}Game", info["game"])
        meta.setValue(f"{META_PREFIX}ModID", info["mod_id"])
        meta.setValue(f"{META_PREFIX}File", info["file"])
        meta.sync()
        self._say(f"Downloaded {info['mod_name']}.")

        if self.option("auto_install"):
            self._organizer.installMod(path, info["mod_name"])

    # == install ==========================================================
    def _on_mod_installed(self, mod: mobase.IModInterface) -> None:
        archive = mod.installationFile()
        if not archive:
            return
        if not os.path.isabs(archive):
            archive = os.path.join(self._organizer.downloadsPath(), archive)
        meta_path = archive + ".meta"
        if not os.path.isfile(meta_path):
            return
        meta = QSettings(meta_path, QSettings.Format.IniFormat)
        mod_id = int(meta.value(f"{META_PREFIX}ModID", 0) or 0)
        if not mod_id:
            return
        mod.setPluginSetting(PLUGIN_NAME, "mod_id", mod_id)
        mod.setPluginSetting(PLUGIN_NAME, "file", str(meta.value(f"{META_PREFIX}File", "") or ""))
        mod.setPluginSetting(PLUGIN_NAME, "game", str(meta.value(f"{META_PREFIX}Game", "") or ""))
        version = str(meta.value("version", "") or "")
        newest = str(meta.value("newestVersion", "") or version)
        if version:
            mod.setVersion(mobase.VersionInfo(version))
        if newest:
            mod.setNewestVersion(mobase.VersionInfo(newest))
        url = str(meta.value("url", "") or "")
        if url:
            mod.setUrl(url)

    # == updates ==========================================================
    def _nymph_mods(self) -> dict[str, dict[int, list[str]]]:
        """game -> mod_id -> [MO2 mod names]"""
        out: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
        mods = self._organizer.modList()
        for name in mods.allMods():
            mod = mods.getMod(name)
            if mod is None:
                continue
            mod_id = mod.pluginSetting(PLUGIN_NAME, "mod_id", 0)
            if not mod_id:
                continue
            game = str(mod.pluginSetting(PLUGIN_NAME, "game", "") or "")
            out[game][int(mod_id)].append(name)
        return out

    def check_updates(self, interactive: bool = False) -> None:
        if not self.has_key():
            if interactive:
                self.open_login("Sign in to check your Nymph Nerds mods for updates.")
            return
        groups = self._nymph_mods()
        if not groups:
            if interactive:
                self._say("No mods from Nymph Nerds are installed yet.")
            return
        api = self._api()

        def work():
            return {game: api.latest_versions(game, sorted(ids)) for game, ids in groups.items()}

        def done(result, err):
            if err:
                self._say(f"Update check failed: {err}")
                return
            mods = self._organizer.modList()
            updates = []
            for game, latest in result.items():
                for mod_id, version in latest.items():
                    for name in groups.get(game, {}).get(mod_id, []):
                        mod = mods.getMod(name)
                        if mod is None or not version:
                            continue
                        newest = mobase.VersionInfo(version)
                        mod.setNewestVersion(newest)
                        if mod.version().isValid() and mod.version() < newest:
                            updates.append(f"{name}: {mod.version().canonicalString()} -> {version}")
            if updates:
                self._say("Updates available:\n  " + "\n  ".join(updates))
            else:
                self._say("All Nymph Nerds mods are up to date.")
            if interactive:
                QMessageBox.information(self._parentWidget(), "Nymph Nerds",
                                        ("Updates available:\n\n" + "\n".join(updates)) if updates
                                        else "All Nymph Nerds mods are up to date.")

        tasks.run(work, done)
