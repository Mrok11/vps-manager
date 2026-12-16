"""Quick Events Console: Nginx / FileBrowser / WireGuard installers."""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, ttk

from ...i18n import t
from ...remote import quick
from ..widgets import alive, confirm, message, post, run_bg
from .base import Page


class InstallCard(ttk.LabelFrame):
    def __init__(self, page: "QuickPage", kind: str, title_key: str, label_key: str, product: str):
        super().__init__(page.cards, text=" " + t(title_key) + " ", padding=8)
        self.page = page
        self.kind = kind
        self.preset = quick.PRESETS[kind]
        self.stop = threading.Event()
        self.running = False

        row = ttk.Frame(self, style="CardInner.TFrame")
        row.pack(fill="x")
        ttk.Label(row, text=t(label_key), style="CardMuted.TLabel").pack(side="left")
        ttk.Label(row, text=product, style="CardHead.TLabel").pack(side="left", padx=6)

        ttk.Label(self, text=t("Enter port: Default ({port})", port=self.preset.default_port),
                  style="Card.TLabel").pack(anchor="w", pady=(8, 0))
        self.port_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.port_var, width=12).pack(anchor="w", pady=(2, 8))

        body = ttk.Frame(self, style="CardInner.TFrame")
        body.pack(fill="both", expand=True)
        self.log = tk.Text(body, height=10, width=30, wrap="word", font="TkFixedFont", state="disabled")
        sb = ttk.Scrollbar(body, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        self.log.tag_configure("ok", foreground="#00c49f")
        self.log.tag_configure("bad", foreground="#ff5c6c")

        btns = ttk.Frame(self, style="CardInner.TFrame")
        btns.pack(fill="x", pady=(8, 0))
        self.install_btn = ttk.Button(btns, text=t("Install"), style="Accent.TButton", command=self.install)
        self.install_btn.pack(side="left")
        ttk.Button(btns, text=t("Dismiss"), command=self.dismiss).pack(side="right")
        self.product = product

    def append(self, line: str) -> None:
        if not alive(self):
            return
        tag = "ok" if line.startswith("System: Done") else ("bad" if line.startswith("System: Failed") else "")
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def dismiss(self) -> None:
        if self.running:
            self.stop.set()
        else:
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.configure(state="disabled")

    def install(self) -> None:
        if self.running:
            return
        try:
            port = quick.validate_port(self.port_var.get(), self.preset.default_port)
        except ValueError as e:
            message(self, t(str(e)), error=True)
            return
        if not confirm(self, t("Install {title} on port {port}?", title=self.product, port=port)):
            return
        self.running = True
        self.stop.clear()
        self.install_btn.configure(state="disabled")
        self.dismiss_log()
        self.append(t("Installation is running..."))
        conn = self.page.conn

        def fn():
            return quick.install(conn, self.kind, port, lambda l: post(lambda l=l: self.append(l)), self.stop)

        def ok(res):
            self.finish(res[0], res[1])

        def err(e):
            self.append(f"System: Failed ({e})")
            self.finish(False, [])

        run_bg(self, fn, ok, err)

    def dismiss_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def finish(self, ok: bool, lines: list[str]) -> None:
        self.running = False
        self.install_btn.configure(state="normal")
        name = self.page.session.name
        if ok:
            self.page.app.notify(name, t("Installation finished: {title}", title=self.product))
            cfg = quick.extract_client_config(lines) if self.kind == "vpn" else None
            if cfg and confirm(self, t("WireGuard is ready. Save the client config?")):
                path = filedialog.asksaveasfilename(parent=self.winfo_toplevel(), initialfile="client1.conf",
                                                    defaultextension=".conf")
                if path:
                    with open(path, "w", encoding="utf-8", newline="\n") as f:
                        f.write(cfg)
        else:
            self.page.app.notify(name, t("Installation failed: {title}", title=self.product))


class QuickPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.cards = ttk.Frame(self)
        self.cards.pack(fill="both", expand=True)
        self.cards.columnconfigure((0, 1, 2), weight=1, uniform="q")
        self.cards.rowconfigure(0, weight=1)
        specs = [("vpn", "Make VPN", "VPN protocol:", "WireGuard"),
                 ("web", "Make websites", "Website:", "Nginx"),
                 ("files", "Make file storage", "File storage:", "FileBrowser")]
        self.items = []
        for i, (kind, title, label, product) in enumerate(specs):
            c = InstallCard(self, kind, title, label, product)
            c.grid(row=0, column=i, sticky="nsew", padx=4)
            self.items.append(c)
