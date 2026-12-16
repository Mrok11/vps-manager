"""Server list view and connected-server view."""
from __future__ import annotations

import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

from ..i18n import t
from ..ssh import Connection, SSHError, format_ping, ping_host
from .pages.base import Page
from .widgets import ScrollFrame, SearchBox, alive, ask_text, confirm, message, popup_menu, post, run_bg

PING_INTERVAL_MS = 10_000


class ServerListView(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.statuses: dict[str, str] = {}
        self.labels: dict[str, ttk.Label] = {}
        self.query = ""
        self._after = None
        self._pinging = False
        self.connecting: str | None = None

        top = ttk.Frame(self, style="Top.TFrame", padding=(16, 12))
        top.pack(fill="x")
        ttk.Label(top, text="VPS-manager", style="TopTitle.TLabel").pack(side="left")
        ttk.Label(top, text="  /  " + t("Servers List"), style="TopMuted.TLabel").pack(side="left")
        ttk.Button(top, text="⚙️", width=3, style="Icon.TButton", command=lambda: app.open_settings(0)).pack(side="right")
        ttk.Button(top, text="⟳", width=3, style="Icon.TButton", command=self.refresh).pack(side="right", padx=6)
        ttk.Button(top, text=t("+Add new server"), style="Accent.TButton", command=self.add_server).pack(side="right", padx=6)
        ttk.Separator(self).pack(fill="x")

        wrap = ttk.Frame(self, padding=16)
        wrap.pack(fill="both", expand=True)

        tools = ttk.Frame(wrap)
        tools.pack(fill="x", pady=(0, 10))
        SearchBox(tools, self.on_search, width=28).pack(side="left")

        card = ttk.Frame(wrap, style="Card.TFrame", padding=12)
        card.pack(fill="both", expand=True)

        head = ttk.Frame(card, style="CardInner.TFrame")
        head.pack(fill="x", pady=(0, 6))
        for col, text in enumerate((t("Server name"), t("IP"), t("User name"), t("Status"))):
            ttk.Label(head, text=text, style="CardHead.TLabel").grid(row=0, column=col, sticky="w", padx=(8, 0))
        self._configure_columns(head)
        ttk.Separator(card).pack(fill="x", pady=(0, 4))

        self.scroll = ScrollFrame(card, app.theme, bg=app.theme.card_bg, inner_style="CardInner.TFrame")
        self.scroll.pack(fill="both", expand=True)
        self.empty = ttk.Label(card, text=t("No servers yet. Click \"+Add new server\"."), style="CardMuted.TLabel")
        self.render()
        self.refresh()
        self._schedule()

    @staticmethod
    def _configure_columns(frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=3, uniform="c", minsize=150)
        frame.columnconfigure(1, weight=3, uniform="c", minsize=140)
        frame.columnconfigure(2, weight=2, uniform="c", minsize=100)
        frame.columnconfigure(3, weight=2, uniform="c", minsize=110)
        frame.columnconfigure(4, minsize=110)
        frame.columnconfigure(5, minsize=40)

    # rendering ----------------------------------------------------------------
    def on_search(self, text: str) -> None:
        self.query = text.strip().lower()
        self.render()

    def servers(self) -> list[dict]:
        servers = self.app.storage.list_servers()
        if self.query:
            servers = [
                s for s in servers
                if self.query in s["name"].lower()
                or self.query in s["host"].lower()
                or self.query in s.get("user", "").lower()
            ]
        return servers

    def render(self) -> None:
        for w in self.scroll.inner.winfo_children():
            w.destroy()
        self.labels.clear()
        servers = self.servers()
        if not servers:
            self.empty.pack(pady=30)
        else:
            self.empty.pack_forget()
        self._configure_columns(self.scroll.inner)
        for i, s in enumerate(servers):
            r = i * 2
            sid = s["id"]
            ttk.Label(self.scroll.inner, text=s["name"], style="CardHead.TLabel").grid(row=r, column=0, sticky="w", padx=(8, 0), pady=8)
            ttk.Label(self.scroll.inner, text=f"{s['host']}:{s.get('port', 22)}" if s.get("port", 22) != 22 else s["host"], style="Card.TLabel").grid(row=r, column=1, sticky="w", pady=8)
            ttk.Label(self.scroll.inner, text=s.get("user", "root"), style="CardMuted.TLabel").grid(row=r, column=2, sticky="w", pady=8)
            st = ttk.Label(self.scroll.inner, text=self.localised(self.statuses[sid]) if sid in self.statuses else "…", style="Card.TLabel")
            st.grid(row=r, column=3, sticky="w", pady=8)
            self.labels[sid] = st
            ttk.Button(self.scroll.inner, text=t("Connect"), style="Accent.TButton",
                       command=lambda s=s: self.connect(s)).grid(row=r, column=4, padx=6, pady=6)
            more = ttk.Button(self.scroll.inner, text="⋮", width=3, style="Icon.TButton")
            more.configure(command=lambda s=s, b=more: self.menu(s, b))
            more.grid(row=r, column=5, padx=(0, 6), pady=6)
            for w in self.scroll.inner.grid_slaves(row=r):
                if isinstance(w, ttk.Label):
                    w.bind("<Button-3>", lambda e, s=s: self.menu_at(s, e))
            if i < len(servers) - 1:
                ttk.Separator(self.scroll.inner).grid(row=r + 1, column=0, columnspan=6, sticky="ew")

    # status ----------------------------------------------------------------------
    def refresh(self) -> None:
        if self._pinging:
            return
        self._pinging = True
        servers = self.app.storage.list_servers()

        def fn():
            def one(s):
                status, ms = ping_host(s["host"], s.get("port", 22), 2.0)
                return s["id"], format_ping(status, ms)

            with ThreadPoolExecutor(max_workers=8) as ex:
                return dict(ex.map(one, servers))

        def ok(res):
            self._pinging = False
            self.statuses.update(res)
            for sid, lbl in self.labels.items():
                if alive(lbl) and sid in res:
                    lbl.configure(text=self.localised(res[sid]))

        def err(e):
            self._pinging = False

        run_bg(self, fn, ok, err)

    @staticmethod
    def localised(text: str) -> str:
        return text.replace("Offline", t("Offline")).replace("Timeout", t("Timeout"))

    def _schedule(self) -> None:
        self._after = self.after(PING_INTERVAL_MS, self._tick)

    def _tick(self) -> None:
        if not alive(self):
            return
        self.refresh()
        self._schedule()

    # actions ----------------------------------------------------------------------
    def menu(self, server: dict, button: tk.Widget) -> None:
        ev = type("E", (), {"x_root": button.winfo_rootx(), "y_root": button.winfo_rooty() + button.winfo_height()})()
        self.menu_at(server, ev)

    def menu_at(self, server: dict, ev) -> None:
        popup_menu(self, ev, [
            (t("Edit server"), lambda: self.edit_server(server)),
            (t("Delete server"), lambda: self.delete_server(server)),
            None,
            (t("Reboot"), lambda: self.reboot(server)),
        ])

    def add_server(self) -> None:
        from .server_dialog import ServerDialog
        srv = ServerDialog(self, self.app).show()
        if srv:
            self.app.storage.add_server(srv)
            self.render()
            self.refresh()

    def edit_server(self, server: dict) -> None:
        from .server_dialog import ServerDialog
        srv = ServerDialog(self, self.app, server).show()
        if srv:
            self.app.storage.update_server(srv)
            self.statuses.pop(srv["id"], None)
            self.render()
            self.refresh()

    def delete_server(self, server: dict) -> None:
        if confirm(self, t("You want to delete: [{name}, {ip}]?", name=server["name"], ip=server["host"])):
            self.app.storage.delete_server(server["id"])
            self.render()

    def reboot(self, server: dict) -> None:
        if not confirm(self, t("Reboot server [{name}, {ip}]?", name=server["name"], ip=server["host"])):
            return
        server = self.ensure_password(server)
        if server is None:
            return
        storage = self.app.storage

        def fn():
            conn = Connection(server, str(storage.known_hosts), storage.get_key)
            conn.connect()
            try:
                conn.run("systemctl reboot || reboot", sudo=True, timeout=10)
            except SSHError:
                pass  # the connection drops while the server goes down
            finally:
                conn.close()

        def ok(_):
            message(self, t("Reboot command sent"))
            self.after(5000, self.refresh)

        run_bg(self, fn, ok, lambda e: message(self, str(e), error=True))

    def ensure_password(self, server: dict) -> dict | None:
        if server.get("auth") != "key" and not server.get("password"):
            pw = ask_text(self, f"{t('Password:')} {server['user']}@{server['host']}", ok_text=t("Connect"), secret=True)
            if pw is None:
                return None
            server = dict(server, password=pw)
        return server

    def connect(self, server: dict) -> None:
        if self.connecting:
            return
        server = self.ensure_password(server)
        if server is None:
            return
        self.connecting = server["id"]
        lbl = self.labels.get(server["id"])
        if lbl:
            lbl.configure(text="⏳ " + t("Connecting..."))
        self.app.start_session(server, on_done=self._connect_done)

    def _connect_done(self, error: str | None) -> None:
        self.connecting = None
        if error and alive(self):
            message(self, error, error=True)
            self.refresh()


class ServerView(ttk.Frame):
    SECTIONS = [
        ("Folder", "📁", "files", "FilesPage"),
        ("Performance", "📊", "performance", "PerformancePage"),
        ("Logs", "📜", "logs", "LogsPage"),
        ("Quick Events Console", "⚡", "quick", "QuickPage"),
        ("Firewall manager", "🛡", "firewall", "FirewallPage"),
        ("Service management", "⚙", "services", "ServicesPage"),
        ("Scripts library", "📝", "scripts", "ScriptsPage"),
        ("Visual Cron scheduler", "⏰", "cron", "CronPage"),
    ]

    def __init__(self, parent, app, session):
        super().__init__(parent)
        self.app = app
        self.session = session
        self.pages: dict[str, Page] = {}
        self.current: str | None = None
        self.buttons: dict[str, ttk.Button] = {}
        self.indicators: dict[str, tk.Frame] = {}

        # Left sidebar (3x-ui full-height sider)
        side = ttk.Frame(self, style="Side.TFrame", width=220)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = ttk.Frame(side, style="Side.TFrame", padding=(16, 14))
        brand.pack(fill="x")
        ttk.Label(brand, text="VPS-manager", style="SideBrand.TLabel").pack(anchor="w")
        ttk.Separator(side).pack(fill="x", pady=(0, 8))

        for title, icon, key, _cls in self.SECTIONS:
            row = ttk.Frame(side, style="Side.TFrame")
            row.pack(fill="x", pady=1)
            ind = tk.Frame(row, width=3, bg=app.theme.side_bg)
            ind.pack(side="left", fill="y")
            b = ttk.Button(row, text=f"{icon}  {t(title)}", style="Side.TButton", command=lambda k=key: self.show(k))
            b.pack(side="left", fill="x", expand=True)
            self.buttons[key] = b
            self.indicators[key] = ind

        ttk.Separator(self, orient="vertical").pack(side="left", fill="y")

        # Right area: top bar + page content
        main = ttk.Frame(self)
        main.pack(side="left", fill="both", expand=True)

        top = ttk.Frame(main, style="Top.TFrame", padding=(16, 10))
        top.pack(fill="x")
        ttk.Label(top, text=session.name, style="TopTitle.TLabel").pack(side="left")
        ttk.Label(top, text=f"   {session.server['user']}@{session.host}:{session.conn.port}", style="TopMuted.TLabel").pack(side="left")
        ttk.Button(top, text="⚙️", width=3, style="Icon.TButton", command=lambda: app.open_settings(0)).pack(side="right")
        ttk.Button(top, text=t("Disconnect"), command=app.disconnect).pack(side="right", padx=8)
        self.ping_var = tk.StringVar()
        ttk.Label(top, textvariable=self.ping_var, style="Top.TLabel").pack(side="right", padx=8)
        ttk.Separator(main).pack(fill="x")

        self.content = ttk.Frame(main)
        self.content.pack(fill="both", expand=True)
        self.show("files")
        self._tick()

    def _tick(self) -> None:
        if not alive(self):
            return
        ms = self.session.sampler.ping_ms
        self.ping_var.set("🟢 " + (f"{ms} ms" if ms is not None else "…"))
        self.after(2000, self._tick)

    def _page(self, key: str) -> Page:
        if key not in self.pages:
            from .pages import cron, files, firewall, logs, performance, quick, scripts, services
            mods = {"files": files.FilesPage, "performance": performance.PerformancePage, "logs": logs.LogsPage,
                    "quick": quick.QuickPage, "firewall": firewall.FirewallPage, "services": services.ServicesPage,
                    "scripts": scripts.ScriptsPage, "cron": cron.CronPage}
            self.pages[key] = mods[key](self.content, self.app, self.session)
        return self.pages[key]

    def show(self, key: str) -> None:
        if self.current:
            old = self.pages.get(self.current)
            if old:
                old.on_hide()
                old.pack_forget()
            self.buttons[self.current].configure(style="Side.TButton")
            self.indicators[self.current].configure(bg=self.app.theme.side_bg)
        self.current = key
        self.buttons[key].configure(style="SideActive.TButton")
        self.indicators[key].configure(bg=self.app.theme.accent_active)
        page = self._page(key)
        page.pack(fill="both", expand=True)
        page.on_show()

    def shutdown(self) -> None:
        for p in self.pages.values():
            try:
                p.on_hide()
            except Exception:
                pass
