"""Add / edit server dialog."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..i18n import t
from ..ssh import test_connection
from .widgets import Dialog, run_bg


class ServerDialog(Dialog):
    def __init__(self, parent, app, server: dict | None = None):
        super().__init__(parent, t("Edit server") if server else t("Add new server"))
        self.app = app
        self.server = server
        b = self.body
        self.keys = app.storage.list_keys()
        default_name = server["name"] if server else app.storage.next_default_server_name()

        grid = ttk.Frame(b)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)

        def row(r: int, label: str, var: tk.Variable, show: str | None = None, width: int = 30):
            ttk.Label(grid, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
            e = ttk.Entry(grid, textvariable=var, width=width, show=show or "")
            e.grid(row=r, column=1, sticky="ew", pady=3)
            return e

        self.name = tk.StringVar(value=default_name)
        self.host = tk.StringVar(value=server["host"] if server else "")
        self.port = tk.StringVar(value=str(server.get("port", 22)) if server else "")
        self.user = tk.StringVar(value=server.get("user", "root") if server else "root")
        row(0, t("Name server:"), self.name)
        self.host_entry = row(1, t("IP:"), self.host)
        row(2, t("Enter SSH port: Default (22)"), self.port, width=8)
        row(3, t("User:"), self.user)

        self.auth = tk.StringVar(value=server.get("auth", "password") if server else "password")
        arow = ttk.Frame(grid)
        arow.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 2))
        ttk.Radiobutton(arow, text=t("Password"), value="password", variable=self.auth, command=self._auth_changed).pack(side="left", padx=(0, 16))
        ttk.Radiobutton(arow, text=t("SSH-key"), value="key", variable=self.auth, command=self._auth_changed).pack(side="left")

        self.pw_label = ttk.Label(grid, text=t("Password:"))
        self.password = tk.StringVar(value=server.get("password", "") if server else "")
        self.pw_entry = ttk.Entry(grid, textvariable=self.password, show="•")
        self.key_label = ttk.Label(grid, text=t("SSH-key:"))
        self.key_var = tk.StringVar()
        self.key_combo = ttk.Combobox(grid, textvariable=self.key_var, state="readonly",
                                      values=[f"{k['name']}  ({k['path']})" for k in self.keys])
        if server and server.get("key_id"):
            for i, k in enumerate(self.keys):
                if k["id"] == server["key_id"]:
                    self.key_combo.current(i)
        elif self.keys:
            self.key_combo.current(0)
        self._auth_changed()

        self.msg = tk.StringVar()
        self.msg_label = ttk.Label(b, textvariable=self.msg, wraplength=380, justify="left")
        self.msg_label.pack(anchor="w", pady=(8, 0))

        self.test_btn = ttk.Button(b, text=t("Test"), command=self.test)
        bar = self.buttons((t("Save") if server else t("Add"), self.submit, "Accent.TButton"), (t("Dismiss"), self.cancel, ""))
        self.test_btn.pack(in_=bar, side="left")
        self.bind("<Return>", lambda e: self.submit())
        self.host_entry.focus_set()

    def _auth_changed(self) -> None:
        for w in (self.pw_label, self.pw_entry, self.key_label, self.key_combo):
            w.grid_forget()
        if self.auth.get() == "password":
            self.pw_label.configure(text=t("Password:"))
            self.pw_label.grid(row=5, column=0, sticky="w", pady=3, padx=(0, 10))
            self.pw_entry.grid(row=5, column=1, sticky="ew", pady=3)
        else:
            self.key_label.grid(row=5, column=0, sticky="w", pady=3, padx=(0, 10))
            self.key_combo.grid(row=5, column=1, sticky="ew", pady=3)
            self.pw_label.configure(text=t("Key passphrase (optional):"))
            self.pw_label.grid(row=6, column=0, sticky="w", pady=3, padx=(0, 10))
            self.pw_entry.grid(row=6, column=1, sticky="ew", pady=3)

    def _collect(self) -> dict:
        host = self.host.get().strip()
        if not host:
            raise ValueError(t("Fill in the IP / host"))
        port_text = self.port.get().strip()
        if port_text and (not port_text.isdigit() or not 1 <= int(port_text) <= 65535):
            raise ValueError(t("Port must be a number 1-65535"))
        auth = self.auth.get()
        key_id = ""
        if auth == "key":
            idx = self.key_combo.current()
            if idx < 0 or idx >= len(self.keys):
                raise ValueError(t("Select an SSH-key (add one in Settings -> SSH-key manager)"))
            key_id = self.keys[idx]["id"]
        srv = dict(self.server or {})
        srv.update({
            "name": self.name.get().strip() or self.app.storage.next_default_server_name(),
            "host": host,
            "port": int(port_text) if port_text else 22,
            "user": self.user.get().strip() or "root",
            "auth": auth,
            "key_id": key_id,
            "password": self.password.get(),
        })
        return srv

    def test(self) -> None:
        try:
            srv = self._collect()
        except ValueError as e:
            self._show(str(e), True)
            return
        self.test_btn.configure(state="disabled")
        self._show(t("Connecting..."), False)
        storage = self.app.storage

        def fn():
            return test_connection(srv, str(storage.known_hosts), storage.get_key)

        def ok(res):
            self.test_btn.configure(state="normal")
            good, text = res
            self._show(("✔ " + t("Connection OK")) if good else (t("Connection failed") + ": " + text), not good)

        run_bg(self, fn, ok, lambda e: (self.test_btn.configure(state="normal"), self._show(str(e), True)))

    def _show(self, text: str, error: bool) -> None:
        self.msg.set(text)
        self.msg_label.configure(foreground="#d33" if error else "#2a8f4f")

    def submit(self) -> None:
        try:
            self.ok(self._collect())
        except ValueError as e:
            self._show(str(e), True)
