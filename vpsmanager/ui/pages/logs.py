"""Logs page: live server system logs (journalctl / syslog) and /var/log files."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk

from ...i18n import t
from ...remote import logs as rlogs
from ..widgets import alive, confirm
from .base import Page

LIVE_INTERVAL_MS = 3000


class LogsPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.lines: list[str] = []
        self._visible = False
        self._live_after: str | None = None
        self._loading = False
        self._last_rendered: list[tuple[str, str]] | None = None

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        self.level_vars = {lvl: tk.BooleanVar(value=True) for lvl in rlogs.LEVELS}
        for lvl in rlogs.LEVELS:
            ttk.Checkbutton(bar, text=t(lvl), variable=self.level_vars[lvl], command=self.render).pack(side="left", padx=(0, 8))
        self.live_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text=t("Live"), variable=self.live_var, command=self._toggle_live).pack(side="left", padx=(4, 8))
        ttk.Button(bar, text="⟳", width=3, style="Icon.TButton", command=self.load).pack(side="left", padx=(4, 4))
        ttk.Button(bar, text=t("Clear"), command=self.clear).pack(side="left", padx=4)
        ttk.Button(bar, text=t("Download"), command=self.download).pack(side="left", padx=4)

        self.file_var = tk.StringVar(value=rlogs.SYSTEM_JOURNAL)
        self.combo = ttk.Combobox(bar, textvariable=self.file_var, values=rlogs.DEFAULT_LOGS, width=32)
        self.combo.pack(side="right")
        self.combo.bind("<<ComboboxSelected>>", lambda e: self.load())
        self.combo.bind("<Return>", lambda e: self.load())

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.text = tk.Text(body, wrap="none", font="TkFixedFont", state="disabled")
        ysb = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        xsb = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        ysb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        xsb.pack(fill="x")
        self.text.tag_configure("Error", foreground="#ff5c6c" if self.theme.dark else "#cf1322")
        self.text.tag_configure("Warning", foreground="#faad14" if self.theme.dark else "#b87400")
        self.text.tag_configure("Info", foreground=self.theme.fg)

        find = ttk.Frame(self)
        find.pack(fill="x", pady=(6, 0))
        ttk.Label(find, text=t("Find:")).pack(side="left")
        self.find_var = tk.StringVar()
        ttk.Entry(find, textvariable=self.find_var).pack(side="left", fill="x", expand=True, padx=6)
        self.find_var.trace_add("write", lambda *a: self.render())
        self.status_bar(find).pack(side="right")

    def on_show(self) -> None:
        self._visible = True
        self.bg(lambda: rlogs.discover_logs(self.conn), lambda logs: self.combo.configure(values=logs), lambda e: None)
        self.load()
        self._schedule_live()

    def on_hide(self) -> None:
        self._visible = False
        self._cancel_live()

    def _toggle_live(self) -> None:
        if self.live_var.get() and self._visible:
            self._schedule_live()
        else:
            self._cancel_live()

    def _schedule_live(self) -> None:
        self._cancel_live()
        if self._visible and self.live_var.get() and alive(self):
            self._live_after = self.after(LIVE_INTERVAL_MS, self._live_tick)

    def _cancel_live(self) -> None:
        if self._live_after is not None:
            try:
                self.after_cancel(self._live_after)
            except tk.TclError:
                pass
            self._live_after = None

    def _live_tick(self) -> None:
        self._live_after = None
        if not self._visible or not self.live_var.get() or not alive(self):
            return
        self.load(silent=True)
        self._schedule_live()

    def load(self, silent: bool = False) -> None:
        if self._loading:
            return
        path = self.file_var.get().strip()
        if not path:
            return
        self._loading = True
        if not silent:
            self.set_status(t("Loading..."))

        def ok(lines):
            self._loading = False
            self.lines = lines
            if not silent:
                self.set_status("")
            self.render(keep_scroll=silent)

        def err(e):
            self._loading = False
            if not silent:
                self.show_error(e)

        self.bg(lambda: rlogs.read_log(self.conn, path), ok, err)

    def render(self, keep_scroll: bool = False) -> None:
        levels = {l for l, v in self.level_vars.items() if v.get()}
        rows = rlogs.filter_lines(self.lines, levels, self.find_var.get())
        if keep_scroll and rows == self._last_rendered:
            return
        self._last_rendered = rows
        at_bottom = self.text.yview()[1] >= 0.99
        prev_top = self.text.yview()[0]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if not rows:
            self.text.insert("end", t("Log is empty") + "\n", "Info")
        for lvl, line in rows:
            self.text.insert("end", line + "\n", lvl)
        self.text.configure(state="disabled")
        if not keep_scroll or at_bottom:
            self.text.see("end")
        else:
            self.text.yview_moveto(prev_top)

    def clear(self) -> None:
        path = self.file_var.get().strip()
        if not confirm(self, t("Clear log \"{path}\"?", path=path)):
            return
        self._last_rendered = None
        self.bg(lambda: rlogs.clear_log(self.conn, path), lambda _: self.load())

    def download(self) -> None:
        path = self.file_var.get().strip()
        name = "system-journal.log" if path == rlogs.SYSTEM_JOURNAL else (path.rsplit("/", 1)[-1] or "server.log")
        local = filedialog.asksaveasfilename(parent=self.winfo_toplevel(), initialfile=name)
        if not local:
            return
        self.bg(lambda: rlogs.download_log(self.conn, path, local),
                lambda _: self.set_status(t("Downloaded: {name}", name=name)))
