"""Service management page (systemd + Docker)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...i18n import t
from ...remote import services as svc
from ..widgets import SearchBox, Table, alive, popup_menu
from .base import Page


class ServicesPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.items: dict[str, svc.Item] = {}
        self.loaded = False

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        self.kind = tk.StringVar(value="system")
        for key, label in (("system", "System service"), ("docker", "Docker service"), ("all", "All service")):
            ttk.Radiobutton(bar, text=t(label), value=key, variable=self.kind, command=self.reload).pack(side="left", padx=(0, 10))
        ttk.Button(bar, text="⟳", width=3, style="Icon.TButton", command=self.reload).pack(side="right")
        SearchBox(bar, lambda q: self.table.filter(q), width=18).pack(side="right", padx=8)

        ttk.Label(self, text=t("Processes"), style="Head.TLabel").pack(anchor="w", pady=(0, 4))
        self.table = Table(self, [("name", t("Name"), 240), ("kind", t("Type"), 80), ("status", t("Status"), 90),
                                  ("cpu", "CPU %", 70), ("ram", "RAM %", 70), ("auto", t("Auto start"), 80)],
                           on_context=self.context, anchor_map={"cpu": "e", "ram": "e", "auto": "center"})
        self.table.pack(fill="both", expand=True)
        self.status_bar().pack(fill="x", pady=(6, 0))

    def on_show(self) -> None:
        if not self.loaded:
            self.loaded = True
            self.reload()

    def reload(self) -> None:
        self.set_status(t("Loading..."))
        kind = self.kind.get()

        def ok(items):
            self.items = {f"{i.kind}:{i.name}": i for i in items}
            rows = []
            for key, i in self.items.items():
                rows.append((key, (i.name, t("System") if i.kind == "system" else t("Docker"),
                                   ("🟢 " if i.running else "🔴 ") + (t("Active") if i.running else t(i.status)),
                                   f"{i.cpu:.1f}", f"{i.ram:.1f}", t("On") if i.autostart else t("Off"))))
            self.table.set_rows(rows)
            self.set_status(f"{len(rows)}")

        self.bg(lambda: svc.load(self.conn, kind), ok)

    def context(self, ev, iid: str | None) -> None:
        if not iid:
            return
        item = self.items.get(iid)
        if not item:
            return
        popup_menu(self, ev, [
            (t("Start/Stop") + f"  ({'Stop' if item.running else 'Start'})", lambda: self.act(lambda: svc.start_stop(self.conn, item))),
            (t("Restart"), lambda: self.act(lambda: svc.restart(self.conn, item))),
            None,
            (t("Auto start") + ":  " + (t("Off") if item.autostart else t("On")),
             lambda: self.act(lambda: svc.set_autostart(self.conn, item, not item.autostart))),
        ])

    def act(self, fn) -> None:
        self.set_status(t("Working..."))
        self.bg(fn, lambda _: self.reload())
