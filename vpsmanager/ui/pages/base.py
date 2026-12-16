"""Base class for pages shown in the server view."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Callable

from ...i18n import t
from ..widgets import alive, message, run_bg


class Page(ttk.Frame):
    def __init__(self, parent: tk.Misc, app, session):
        super().__init__(parent, padding=10)
        self.app = app
        self.session = session
        self.conn = session.conn
        self.theme = app.theme
        self.status_var = tk.StringVar()

    # lifecycle ----------------------------------------------------------
    def on_show(self) -> None:
        """Called every time the page becomes visible."""

    def on_hide(self) -> None:
        """Called when another page is selected or the session ends."""

    # helpers ------------------------------------------------------------
    def bg(self, fn: Callable[[], Any], ok: Callable[[Any], None] | None = None,
           err: Callable[[Exception], None] | None = None) -> None:
        run_bg(self, fn, ok, err or self.show_error)

    def show_error(self, e: Exception | str) -> None:
        self.status_var.set("")
        if alive(self):
            message(self, str(e), error=True)

    def set_status(self, text: str) -> None:
        if alive(self):
            self.status_var.set(text)

    def status_bar(self, parent: tk.Misc | None = None) -> ttk.Label:
        lbl = ttk.Label(parent or self, textvariable=self.status_var, style="Muted.TLabel")
        return lbl

    def header(self, title: str) -> ttk.Frame:
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text=t(title), style="Head.TLabel").pack(side="left")
        return bar
