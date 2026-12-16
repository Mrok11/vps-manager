"""Firewall manager page (ufw)."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk
from typing import Any

from ...i18n import t
from ...remote import firewall as fw
from ...ssh import SSHError
from ..widgets import Dialog, SearchBox, Table, alive, ask_text, confirm, message, popup_menu
from .base import Page


class AddPortDialog(Dialog):
    def __init__(self, parent):
        super().__init__(parent, t("Add new port"))
        b = self.body
        self.proto = tk.StringVar(value="tcp")
        row = ttk.Frame(b)
        row.pack(fill="x")
        for p in fw.PROTOS:
            ttk.Radiobutton(row, text=p.upper() if p != "both" else "Both", value=p, variable=self.proto).pack(side="left", padx=(0, 12))
        ttk.Label(b, text=t("Port:")).pack(anchor="w", pady=(10, 0))
        self.port = tk.StringVar()
        e = ttk.Entry(b, textvariable=self.port, width=24)
        e.pack(anchor="w")
        ttk.Label(b, text="443  |  8000:8100", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(b, text=t("Note:")).pack(anchor="w", pady=(8, 0))
        self.note = tk.StringVar()
        ttk.Entry(b, textvariable=self.note, width=34).pack(anchor="w")

        self.allow = tk.StringVar(value="any")
        row2 = ttk.Frame(b)
        row2.pack(fill="x", pady=(10, 0))
        ttk.Radiobutton(row2, text=t("Allow IP: Any"), value="any", variable=self.allow).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(row2, text=t("Allow IP: Custom"), value="custom", variable=self.allow).pack(side="left")
        self.ips: list[str] = []
        self.ip_btn = ttk.Button(b, text=t("Open custom IP file"), command=self.pick_file)
        self.ip_btn.pack(anchor="w", pady=(6, 0))
        self.err = ttk.Label(b, text="", foreground="#d33", wraplength=320)
        self.err.pack(anchor="w", pady=(6, 0))
        self.buttons((t("Add"), self.submit, "Accent.TButton"), (t("Dismiss"), self.cancel, ""))
        self.bind("<Return>", lambda e: self.submit())
        e.focus_set()

    def pick_file(self) -> None:
        path = filedialog.askopenfilename(parent=self, title=t("Select an IP file"),
                                          filetypes=[("Text", "*.txt *.lst *.list"), ("All", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                self.ips = fw.parse_ip_list(f.read())
        except (ValueError, OSError) as e:
            self.ips = []
            self.err.configure(text=str(e))
            return
        self.allow.set("custom")
        self.ip_btn.configure(text=f"{len(self.ips)} IP: {path.replace(chr(92), '/').rsplit('/', 1)[-1]}")
        self.err.configure(text="")

    def submit(self) -> None:
        try:
            port = fw.validate_port(self.port.get())
            source = "Any"
            if self.allow.get() == "custom":
                if not self.ips:
                    raise ValueError(t("Select an IP file"))
                source = ", ".join(self.ips)
        except ValueError as e:
            self.err.configure(text=str(e))
            return
        self.ok(fw.Rule(port, self.proto.get(), source, self.note.get().strip(), True))


class FirewallPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.rules: list[fw.Rule] = []
        self.enabled = False
        self.loaded = False
        self.firewall = fw.Firewall(self.conn)
        self.ssh_port = self.conn.port
        self._busy_toggle = False

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text=t("Firewall:"), style="Head.TLabel").pack(side="left")
        self.state_var = tk.StringVar(value="off")
        ttk.Radiobutton(bar, text=t("On"), value="on", variable=self.state_var, command=self.toggle_fw).pack(side="left", padx=(8, 4))
        ttk.Radiobutton(bar, text=t("Off"), value="off", variable=self.state_var, command=self.toggle_fw).pack(side="left", padx=4)
        ttk.Button(bar, text=t("Add new port"), style="Accent.TButton", command=self.add_port).pack(side="right")
        ttk.Button(bar, text=t("Refresh"), command=self.reload).pack(side="right", padx=6)
        SearchBox(bar, lambda q: self.table.filter(q), width=16).pack(side="right", padx=6)

        self.table = Table(self, [("state", "●", 40), ("port", t("Port:").rstrip(":"), 110), ("proto", "TCP/UDP", 70),
                                  ("source", t("Source"), 190), ("note", t("Note"), 220)],
                           on_context=self.context, on_double=lambda iid: self.toggle_rule(iid),
                           anchor_map={"state": "center"})
        self.table.pack(fill="both", expand=True)
        self.status_bar().pack(fill="x", pady=(6, 0))

    def on_show(self) -> None:
        if not self.loaded:
            self.loaded = True
            self.reload()

    # data ----------------------------------------------------------------
    def reload(self) -> None:
        self.set_status(t("Loading..."))
        sid = self.session.server["id"]

        def fn():
            if not self.firewall.installed():
                return None
            enabled, live = self.firewall.status()
            return enabled, live

        def ok(res):
            if res is None:
                self.set_status("")
                if confirm(self, t("ufw is not installed on the server. Install it?")):
                    self.set_status(t("Working..."))
                    self.bg(lambda: self.firewall.install(), lambda _: self.reload())
                return
            enabled, live = res
            stored = self.app.storage.get_fw_rules(sid)
            self.enabled = enabled
            self._set_state(enabled)
            self.rules = self._merge(live, stored)
            self.app.storage.save_fw_rules(sid, [self._dump(r) for r in self.rules if not getattr(r, "virtual", False)])
            self.set_status("")
            self.render()

        self.bg(fn, ok)

    @staticmethod
    def _dump(r: fw.Rule) -> dict[str, Any]:
        return {"port": r.port, "proto": r.proto, "source": r.source, "note": r.note, "active": r.active}

    def _merge(self, live: list[fw.Rule], stored: list[dict[str, Any]]) -> list[fw.Rule]:
        by_key = {(s["port"], s["proto"], s["source"]): s for s in stored}
        merged: list[fw.Rule] = []
        seen = set()
        for r in live:
            r.note = by_key.get(r.key, {}).get("note", "")
            r.active = True
            merged.append(r)
            seen.add(r.key)
        for s in stored:  # rules the user switched off keep living in the local list
            key = (s["port"], s["proto"], s["source"])
            if not s.get("active", True) and key not in seen:
                merged.append(fw.Rule(s["port"], s["proto"], s["source"], s.get("note", ""), False))
        if not any(fw.is_ssh_rule(r, self.ssh_port) and r.source == "Any" for r in merged):
            virtual = fw.Rule(str(self.ssh_port), "tcp", "Any", "", True)
            virtual.virtual = True  # type: ignore[attr-defined]
            merged.insert(0, virtual)
        merged.sort(key=lambda r: (not fw.is_ssh_rule(r, self.ssh_port), int(r.port.split(":")[0])))
        return merged

    def _iid(self, r: fw.Rule) -> str:
        return "|".join(r.key)

    def render(self) -> None:
        rows = []
        for r in self.rules:
            ssh = fw.is_ssh_rule(r, self.ssh_port)
            note = (t("Active: SSH") + (f"  {r.note}" if r.note else "")) if ssh else r.note
            rows.append((self._iid(r), ("🟢" if r.active else "🔴", r.port, "TCP/UDP" if r.proto == "both" else r.proto.upper(),
                                        t("Allow IP: Any").split(": ")[-1] if r.source == "Any" else r.source, note)))
        self.table.set_rows(rows)

    def rule(self, iid: str) -> fw.Rule | None:
        return next((r for r in self.rules if self._iid(r) == iid), None)

    def _set_state(self, on: bool) -> None:
        self._busy_toggle = True
        self.state_var.set("on" if on else "off")
        self._busy_toggle = False

    # actions ----------------------------------------------------------------
    def toggle_fw(self) -> None:
        if self._busy_toggle:
            return
        want = self.state_var.get() == "on"
        if want == self.enabled:
            return
        if want and not confirm(self, t("Enable the firewall? SSH port {port} will stay open.", port=self.ssh_port)):
            self._set_state(self.enabled)
            return
        self.set_status(t("Working..."))

        def fn():
            if not self.firewall.installed():
                raise SSHError(t("ufw is not installed on the server. Install it?"))
            (self.firewall.enable if want else self.firewall.disable)()

        def err(e):
            self._set_state(self.enabled)
            self.show_error(e)

        self.bg(fn, lambda _: self.reload(), err)

    def add_port(self) -> None:
        rule = AddPortDialog(self).show()
        if not rule:
            return
        self.set_status(t("Working..."))
        sid = self.session.server["id"]

        def fn():
            if not self.firewall.installed():
                raise SSHError(t("ufw is not installed on the server. Install it?"))
            self.firewall.apply(rule)

        def ok(_):
            stored = self.app.storage.get_fw_rules(sid)
            stored = [s for s in stored if (s["port"], s["proto"], s["source"]) != rule.key]
            stored.append(self._dump(rule))
            self.app.storage.save_fw_rules(sid, stored)
            self.reload()

        self.bg(fn, ok)

    def toggle_rule(self, iid: str) -> None:
        r = self.rule(iid)
        if not r:
            return
        if fw.is_ssh_rule(r, self.ssh_port):
            message(self, t("SSH port {port} is protected", port=self.ssh_port), error=True)
            return
        sid = self.session.server["id"]
        self.set_status(t("Working..."))

        def fn():
            (self.firewall.remove if r.active else self.firewall.apply)(r)

        def ok(_):
            stored = [s for s in self.app.storage.get_fw_rules(sid) if (s["port"], s["proto"], s["source"]) != r.key]
            d = self._dump(r)
            d["active"] = not r.active
            stored.append(d)
            self.app.storage.save_fw_rules(sid, stored)
            self.reload()

        self.bg(fn, ok)

    def edit_note(self, iid: str) -> None:
        r = self.rule(iid)
        if not r:
            return
        note = ask_text(self, t("Note:"), r.note, ok_text=t("Save"))
        if note is None:
            return
        r.note = note
        sid = self.session.server["id"]
        stored = [s for s in self.app.storage.get_fw_rules(sid) if (s["port"], s["proto"], s["source"]) != r.key]
        stored.append(self._dump(r))
        self.app.storage.save_fw_rules(sid, stored)
        self.render()

    def delete_rule(self, iid: str) -> None:
        r = self.rule(iid)
        if not r:
            return
        if fw.is_ssh_rule(r, self.ssh_port):
            message(self, t("SSH port {port} is protected", port=self.ssh_port), error=True)
            return
        if not confirm(self, t("Delete rule {port}/{proto}?", port=r.port, proto=r.proto)):
            return
        sid = self.session.server["id"]
        self.set_status(t("Working..."))

        def fn():
            if r.active:
                self.firewall.remove(r)

        def ok(_):
            stored = [s for s in self.app.storage.get_fw_rules(sid) if (s["port"], s["proto"], s["source"]) != r.key]
            self.app.storage.save_fw_rules(sid, stored)
            self.reload()

        self.bg(fn, ok)

    def context(self, ev, iid: str | None) -> None:
        if not iid:
            popup_menu(self, ev, [(t("Add new port"), self.add_port), (t("Refresh"), self.reload)])
            return
        r = self.rule(iid)
        ssh = bool(r and fw.is_ssh_rule(r, self.ssh_port))
        popup_menu(self, ev, [
            ((t("Off") if r and r.active else t("On")), None if ssh else (lambda: self.toggle_rule(iid))),
            (t("Note"), lambda: self.edit_note(iid)),
            None,
            (t("Delete"), None if ssh else (lambda: self.delete_rule(iid))),
        ])
