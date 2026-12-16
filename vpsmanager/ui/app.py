"""Main application window."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

from .. import APP_NAME, i18n, system
from ..i18n import t
from ..session import ServerSession
from ..ssh import SSHError
from ..storage import Storage
from .settings_window import SettingsWindow
from .theme import Theme, apply_theme
from .views import ServerListView, ServerView
from .widgets import Toast, UIBus, alive, message, post, run_bg, set_bus


class App:
    def __init__(self, storage: Storage | None = None):
        self.storage = storage or Storage()
        self.settings = self.storage.get_settings()
        i18n.set_language(self.settings["language"])

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.geometry("1040x660")
        self.root.minsize(880, 560)
        self.bus = UIBus(self.root)
        set_bus(self.bus)

        self.session: ServerSession | None = None
        self.view: tk.Widget | None = None
        self.settings_win: SettingsWindow | None = None
        self.theme = Theme.from_settings(self.settings)
        self.toast: Toast | None = None
        self.font_family = apply_theme(self.root, self.theme)
        self.build()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

    # ---- helpers -------------------------------------------------------------
    @staticmethod
    def post(fn) -> None:
        post(fn)

    def notify(self, title: str, text: str) -> None:
        """OS notification (fallback: in-app toast)."""
        if not self.settings.get("notifications", True):
            return
        if not system.os_notify(title, text):
            if self.toast is None:
                self.toast = Toast(self.root, self.theme)
            self.toast.show(title, text)

    # ---- UI building -------------------------------------------------------------
    def build(self) -> None:
        if isinstance(self.view, ServerView):
            self.view.shutdown()
        for child in self.root.winfo_children():
            if child is not self.settings_win:
                child.destroy()
        self.view = None
        if self.session and not self.session.closed:
            self.view = ServerView(self.root, self, self.session)
        else:
            self.view = ServerListView(self.root, self)
        self.view.pack(fill="both", expand=True)

    def reapply(self, reopen_settings: int | None = None) -> None:
        """Re-reads settings (language / theme) and rebuilds the whole UI."""
        if self.settings_win is not None and alive(self.settings_win):
            self.settings_win.destroy()
        self.settings_win = None
        i18n.set_language(self.settings["language"])
        self.theme = Theme.from_settings(self.settings)
        self.toast = None
        self.font_family = apply_theme(self.root, self.theme)
        self.build()
        if reopen_settings is not None:
            self.root.after(50, lambda: self.open_settings(reopen_settings))

    def open_settings(self, tab: int = 0) -> None:
        if self.settings_win is not None and alive(self.settings_win):
            self.settings_win.lift()
            return
        self.settings_win = SettingsWindow(self, tab)

    # ---- sessions -----------------------------------------------------------------
    def start_session(self, server: dict, on_done) -> None:
        def fn():
            session = ServerSession(
                server, self.storage, self.settings,
                on_alert=lambda title, msg: post(lambda: self.notify(title, msg)),
                on_disconnect=lambda s: post(lambda: self.on_lost(s)))
            try:
                session.open()
            except Exception:
                session.close()
                raise
            return session

        def ok(session: ServerSession):
            self.session = session
            self.build()
            on_done(None)

        def err(e: Exception):
            text = str(e)
            if isinstance(e, SSHError) and "paramiko" in text:
                text = t("paramiko is not installed. Run: pip install paramiko")
            on_done(text or e.__class__.__name__)

        run_bg(self.root, fn, ok, err)

    def disconnect(self) -> None:
        session, self.session = self.session, None
        if session:
            if isinstance(self.view, ServerView):
                self.view.shutdown()
            run_bg(None, session.close)
        self.build()

    def on_lost(self, session: ServerSession) -> None:
        if session is not self.session or session.closed:
            return
        self.notify(APP_NAME, t("SSH connection lost: {name}", name=session.name))
        self.disconnect()
        message(self.root, t("SSH connection lost: {name}", name=session.name), error=True)

    def quit(self) -> None:
        self.bus.stop()
        if isinstance(self.view, ServerView):
            self.view.shutdown()
        if self.session:
            self.session.close()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().run()
