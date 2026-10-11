"""The launcher window and its settings dialog (PySide6)."""

from __future__ import annotations

import copy
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from . import __version__, client, credstore
from .settings import WINDOWS, Server, Settings

STYLE = """
QWidget { font-size: 13px; }
#title { font-size: 22px; font-weight: 600; }
#subtitle { color: palette(placeholder-text); }
#info { border: 1px solid palette(mid); border-radius: 8px; }
#info QLabel[role="key"] { color: palette(placeholder-text); }
#play { font-size: 17px; font-weight: 600; padding: 10px; }
"""


class Pinger(QObject):
    """Checks a login server off the UI thread."""
    result = Signal(str, bool)          # server id, up

    def check(self, server: Server) -> None:
        threading.Thread(target=lambda: self.result.emit(server.id, client.server_up(server)),
                         daemon=True).start()


# --- settings dialog ---------------------------------------------------------------

class SettingsDialog(QDialog):
    """Edits a copy of the settings; nothing is kept unless OK is pressed."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Launcher settings")
        self.resize(720, 480)
        self.settings = copy.deepcopy(settings)
        # Password changes wait for OK too: server id -> new password, or None
        # to forget the stored one.
        self.passwords: dict[str, str | None] = {}
        self._loading = False

        tabs = QTabWidget()
        tabs.addTab(self._servers_tab(), "Servers")
        tabs.addTab(self._game_tab(), "Game")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)
        self._refresh_list(select=self.settings.selected)

    # -- servers tab -----------------------------------------------------------

    def _servers_tab(self) -> QWidget:
        w = QWidget()
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._show_server)
        add, dup, rem = QPushButton("Add"), QPushButton("Duplicate"), QPushButton("Delete")
        add.clicked.connect(self._add)
        dup.clicked.connect(self._duplicate)
        rem.clicked.connect(self._delete)
        left = QVBoxLayout()
        left.addWidget(self.list)
        row = QHBoxLayout()
        for b in (add, dup, rem):
            row.addWidget(b)
        left.addLayout(row)

        self.f_name, self.f_address = QLineEdit(), QLineEdit()
        self.f_port = QSpinBox()
        self.f_port.setRange(1, 65535)
        self.f_realm, self.f_account = QLineEdit(), QLineEdit()
        self.f_password = QLineEdit()
        self.f_password.setEchoMode(QLineEdit.Password)
        self.f_forget = QPushButton("Forget saved password")
        self.f_forget.clicked.connect(self._forget)
        self.f_website = QLineEdit()
        self.f_notes = QPlainTextEdit()
        self.f_notes.setMaximumHeight(90)
        self.f_error = QLabel()
        self.f_error.setStyleSheet("color: #d2565b")
        self.f_error.setWordWrap(True)

        self.f_address.setPlaceholderText("logon.example.org or 192.168.1.20")
        self.f_realm.setPlaceholderText("blank: pick from the realm list")
        self.f_account.setPlaceholderText("pre-filled on the login screen")
        self.f_website.setPlaceholderText("https://…")

        form = QFormLayout()
        form.addRow("Name", self.f_name)
        form.addRow("Realmlist address", self.f_address)
        form.addRow("Login port", self.f_port)
        form.addRow("Realm name", self.f_realm)
        form.addRow("Account", self.f_account)
        pw_row = QHBoxLayout()
        pw_row.addWidget(self.f_password)
        pw_row.addWidget(self.f_forget)
        form.addRow("Password", pw_row)
        form.addRow("Website", self.f_website)
        form.addRow("Notes", self.f_notes)
        form.addRow(self.f_error)
        if not credstore.available():
            self.f_password.setEnabled(False)
            self.f_password.setPlaceholderText("no system keyring (secret-tool)")
            self.f_forget.setEnabled(False)

        for e in (self.f_name, self.f_address, self.f_realm, self.f_account,
                  self.f_website, self.f_password):
            e.textEdited.connect(self._store_form)
        self.f_port.valueChanged.connect(self._store_form)
        self.f_notes.textChanged.connect(self._store_form)

        self.form_box = QWidget()
        self.form_box.setLayout(form)
        lay = QHBoxLayout(w)
        lay.addLayout(left, 2)
        lay.addWidget(self.form_box, 3)
        return w

    def _refresh_list(self, select: str = "") -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.settings.servers:
            item = QListWidgetItem(s.name)
            item.setData(Qt.UserRole, s.id)
            self.list.addItem(item)
        self.list.blockSignals(False)
        ids = [s.id for s in self.settings.servers]
        self.list.setCurrentRow(ids.index(select) if select in ids else 0)
        self.form_box.setEnabled(bool(ids))
        if not ids:
            self._show_server(None)

    def _current(self) -> Server | None:
        item = self.list.currentItem()
        return self.settings.server(item.data(Qt.UserRole)) if item else None

    def _show_server(self, *_):
        s = self._current()
        self._loading = True
        self.f_name.setText(s.name if s else "")
        self.f_address.setText(s.address if s else "")
        self.f_port.setValue(s.port if s else 3724)
        self.f_realm.setText(s.realm_name if s else "")
        self.f_account.setText(s.account if s else "")
        self.f_website.setText(s.website if s else "")
        self.f_notes.setPlainText(s.notes if s else "")
        self.f_password.clear()
        if s and credstore.available():
            pending = self.passwords.get(s.id, ...)
            saved = (pending is not None) if pending is not ... else bool(self._stored(s.id))
            self.f_password.setPlaceholderText("saved — type to replace" if saved
                                               else "not saved")
            self.f_forget.setEnabled(saved)
        self._loading = False
        self._validate()

    def _stored(self, sid: str) -> str | None:
        try:
            return credstore.get(sid)
        except credstore.KeyringUnavailable:
            return None

    def _store_form(self, *_):
        s = self._current()
        if self._loading or not s:
            return
        s.name = self.f_name.text().strip()
        s.address = self.f_address.text().strip()
        s.port = self.f_port.value()
        s.realm_name = self.f_realm.text().strip()
        s.account = self.f_account.text().strip()
        s.website = self.f_website.text().strip()
        s.notes = self.f_notes.toPlainText().strip()
        if self.f_password.text():
            self.passwords[s.id] = self.f_password.text()
        self.list.currentItem().setText(s.name or "(unnamed)")
        self._validate()

    def _validate(self) -> bool:
        problems = []
        for s in self.settings.servers:
            errs = client.validate(s)
            if errs:
                problems.append(f"{s.name or '(unnamed)'}: {errs[0]}")
        self.f_error.setText("\n".join(problems[:3]))
        return not problems

    def _forget(self):
        s = self._current()
        if s:
            self.passwords[s.id] = None
            self._show_server()

    def _add(self):
        s = Server(name="New server", address="127.0.0.1")
        self.settings.servers.append(s)
        self._refresh_list(select=s.id)
        self.f_name.setFocus()
        self.f_name.selectAll()

    def _duplicate(self):
        cur = self._current()
        if not cur:
            return
        s = Server.from_dict({**cur.__dict__, "id": Server(name="", address="").id,
                              "name": f"{cur.name} (copy)"})
        self.settings.servers.append(s)
        self._refresh_list(select=s.id)

    def _delete(self):
        cur = self._current()
        if not cur:
            return
        if QMessageBox.question(self, "Delete server",
                                f"Delete “{cur.name}” and its saved password?") != QMessageBox.Yes:
            return
        self.settings.servers.remove(cur)
        self.passwords[cur.id] = None
        self._refresh_list()

    # -- game tab ---------------------------------------------------------------

    def _game_tab(self) -> QWidget:
        c = self.settings.client
        w = QWidget()
        form = QFormLayout(w)
        self.f_game = QLineEdit(c.game_dir)
        form.addRow("Game folder", self._with_browse(self.f_game, folder=True))
        self.f_args = QLineEdit(c.args)
        self.f_args.setPlaceholderText("extra WoW.exe arguments, e.g. -opengl")
        form.addRow("Arguments", self.f_args)
        self.f_close = QCheckBox("Close the launcher when the game starts")
        self.f_close.setChecked(c.close_on_launch)
        form.addRow("", self.f_close)
        if not WINDOWS:
            self.f_proton = QLineEdit(c.proton)
            self.f_proton.setPlaceholderText("blank: run with wine")
            form.addRow("Proton", self._with_browse(self.f_proton, folder=False))
            self.f_prefix = QLineEdit(c.prefix)
            form.addRow("Proton prefix", self._with_browse(self.f_prefix, folder=True))
            self.f_steam = QLineEdit(c.steam_dir)
            form.addRow("Steam folder", self._with_browse(self.f_steam, folder=True))
            self.f_gamemode = QCheckBox("Run through gamemoderun when installed")
            self.f_gamemode.setChecked(c.gamemode)
            form.addRow("", self.f_gamemode)
        return w

    def _with_browse(self, edit: QLineEdit, folder: bool) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit)
        b = QPushButton("Browse…")

        def pick():
            start = edit.text() or str(Path.home())
            path = (QFileDialog.getExistingDirectory(self, "Choose a folder", start) if folder
                    else QFileDialog.getOpenFileName(self, "Choose a file", start)[0])
            if path:
                edit.setText(path)
        b.clicked.connect(pick)
        row.addWidget(b)
        return box

    def _accept(self):
        if not self._validate():
            QMessageBox.warning(self, "Settings", "Fix the highlighted server first:\n\n"
                                + self.f_error.text())
            return
        c = self.settings.client
        c.game_dir = self.f_game.text().strip()
        c.args = self.f_args.text().strip()
        c.close_on_launch = self.f_close.isChecked()
        if not WINDOWS:
            c.proton = self.f_proton.text().strip()
            c.prefix = self.f_prefix.text().strip()
            c.steam_dir = self.f_steam.text().strip()
            c.gamemode = self.f_gamemode.isChecked()
        failed = []
        for sid, pw in self.passwords.items():
            s = self.settings.server(sid)
            try:
                if pw is None:
                    credstore.delete(sid)
                elif s:
                    credstore.set(sid, f"WoW launcher: {s.name}", pw)
            except credstore.KeyringUnavailable as exc:
                failed.append(f"{s.name if s else sid}: {exc}")
        if failed:
            QMessageBox.warning(self, "Passwords not saved",
                                "The keyring refused:\n" + "\n".join(failed))
        if not self.settings.server(self.settings.selected) and self.settings.servers:
            self.settings.selected = self.settings.servers[0].id
        self.accept()


# --- main window -------------------------------------------------------------------

class Launcher(QWidget):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.status: dict[str, bool | None] = {}
        self.pinger = Pinger()
        self.pinger.result.connect(self._ping_result)
        self.setWindowTitle("WoW Launcher")
        self.setMinimumWidth(460)

        title = QLabel("World of Warcraft")
        title.setObjectName("title")
        sub = QLabel(f"1.12.1 client launcher · v{__version__}")
        sub.setObjectName("subtitle")

        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._select)
        gear = QPushButton("Servers…")
        gear.clicked.connect(self._open_settings)
        pick = QHBoxLayout()
        pick.addWidget(self.combo, 1)
        pick.addWidget(gear)

        info = QFrame()
        info.setObjectName("info")
        grid = QGridLayout(info)
        grid.setColumnStretch(1, 1)
        self.v = {}
        for row, (key, label) in enumerate([("address", "Realmlist"), ("realm", "Realm"),
                                            ("account", "Account"), ("status", "Status"),
                                            ("website", "Website")]):
            k = QLabel(label)
            k.setProperty("role", "key")
            val = QLabel()
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(k, row, 0, Qt.AlignTop)
            grid.addWidget(val, row, 1)
            self.v[key] = val
        self.v["website"].setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.v["website"].setOpenExternalLinks(True)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setProperty("role", "key")
        grid.addWidget(self.notes, 5, 0, 1, 2)

        self.copy_pw = QPushButton("Copy password")
        self.copy_pw.clicked.connect(self._copy_password)
        self.check = QPushButton("Check status")
        self.check.clicked.connect(self._ping_current)
        tools = QHBoxLayout()
        tools.addWidget(self.copy_pw)
        tools.addWidget(self.check)
        tools.addStretch(1)

        self.clear = QCheckBox("Clear the cache on next launch")
        self.clear.setToolTip("Deletes the WDB folder before the game starts: "
                              "stale item and quest data after server changes.")
        self.clear.setChecked(settings.clear_cache_next)
        self.clear.toggled.connect(self._clear_toggled)

        self.play = QPushButton("Play")
        self.play.setObjectName("play")
        self.play.setDefault(True)
        self.play.clicked.connect(self._play)
        self.message = QLabel()
        self.message.setWordWrap(True)

        lay = QVBoxLayout(self)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(8)
        lay.addLayout(pick)
        lay.addWidget(info)
        lay.addLayout(tools)
        lay.addWidget(self.clear)
        lay.addStretch(1)
        lay.addWidget(self.play)
        lay.addWidget(self.message)

        self._fill_combo()
        if not settings.client.game_dir:
            QTimer.singleShot(200, self._first_run)

    # -- servers -------------------------------------------------------------------

    def _fill_combo(self):
        self.combo.blockSignals(True)
        self.combo.clear()
        for s in self.settings.servers:
            self.combo.addItem(s.name, s.id)
        cur = self.settings.current()
        if cur:
            self.combo.setCurrentIndex(self.combo.findData(cur.id))
        self.combo.blockSignals(False)
        self._show()
        self._ping_current()

    def _select(self, _index: int):
        sid = self.combo.currentData()
        if sid:
            self.settings.selected = sid
            self.settings.save()
        self._show()
        self._ping_current()

    def _show(self):
        s = self.settings.current()
        has = s is not None
        self.play.setEnabled(has)
        if not has:
            for val in self.v.values():
                val.setText("—")
            self.notes.setText("Add a server with Servers….")
            self.copy_pw.setEnabled(False)
            return
        self.v["address"].setText(client.realmlist_value(s))
        self.v["realm"].setText(s.realm_name or "choose in game")
        self.v["account"].setText(s.account or "—")
        self.v["website"].setText(f'<a href="{QUrl(s.website).toString()}">{s.website}</a>'
                                  if s.website else "—")
        self.notes.setText(s.notes)
        self.notes.setVisible(bool(s.notes))
        up = self.status.get(s.id)
        self.v["status"].setText({True: "● online", False: "● offline",
                                  None: "checking…"}[up])
        self.v["status"].setStyleSheet({True: "color:#5dbb63", False: "color:#d2565b",
                                        None: ""}[up])
        self.copy_pw.setEnabled(bool(s.account) and credstore.available())

    def _ping_current(self):
        s = self.settings.current()
        if s:
            self.status[s.id] = None
            self._show()
            self.pinger.check(s)

    def _ping_result(self, sid: str, up: bool):
        self.status[sid] = up
        cur = self.settings.current()
        if cur and cur.id == sid:
            self._show()

    def _copy_password(self):
        s = self.settings.current()
        try:
            pw = credstore.get(s.id) if s else None
        except credstore.KeyringUnavailable as exc:
            self._say(f"Keyring unavailable: {exc}", error=True)
            return
        if not pw:
            self._say("No password saved for this server — add one under Servers….")
            return
        clip = QGuiApplication.clipboard()
        clip.setText(pw)
        self._say("Password copied. It is cleared from the clipboard in 30 seconds.")
        # Only clear it if it is still ours: the user may have copied
        # something else since.
        QTimer.singleShot(30_000, lambda: clip.text() == pw and clip.clear())

    def _open_settings(self):
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec() == QDialog.Accepted:
            self.settings.client = dlg.settings.client
            self.settings.servers = dlg.settings.servers
            self.settings.selected = dlg.settings.selected
            self.settings.save()
            self._fill_combo()

    def _first_run(self):
        QMessageBox.information(self, "Welcome",
                                "Choose your WoW 1.12 folder (the one with WoW.exe) "
                                "on the Game tab, and check the server list.")
        self._open_settings()

    # -- launching ------------------------------------------------------------------

    def _clear_toggled(self, on: bool):
        self.settings.clear_cache_next = on
        self.settings.save()

    def _say(self, text: str, error: bool = False):
        self.message.setStyleSheet("color:#d2565b" if error else "")
        self.message.setText(text)

    def _play(self):
        s = self.settings.current()
        game = Path(self.settings.client.game_dir).expanduser()
        try:
            errs = client.check_client(self.settings.client)
            if errs:
                raise client.LaunchError("; ".join(errs))
            client.apply_server(game, s)
            note = ""
            if self.settings.clear_cache_next:
                n = client.clear_cache(game)
                note = f" Cache cleared ({n} files)."
                self.clear.setChecked(False)        # "next launch" only
            client.launch(self.settings.client)
        except (client.LaunchError, OSError) as exc:
            self._say(f"Could not start the game: {exc}", error=True)
            return
        self._say(f"Starting WoW for {s.name}.{note}")
        self.play.setEnabled(False)
        QTimer.singleShot(8000, lambda: self.play.setEnabled(True))
        if self.settings.client.close_on_launch:
            QTimer.singleShot(1500, QApplication.quit)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("wowlauncher")
    app.setDesktopFileName("wowlauncher")
    app.setStyleSheet(STYLE)
    icon = Path(__file__).with_name("icon.png")
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    win = Launcher(Settings.load())
    win.show()
    return app.exec()
