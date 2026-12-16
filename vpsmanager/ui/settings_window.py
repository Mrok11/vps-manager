"""Settings window: Application / Themes / Backup / SSH-key manager / About."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import colorchooser, filedialog, ttk

from .. import APP_NAME, __version__, keys as sshkeys, system
from ..i18n import LANGUAGES, t
from ..remote.files import format_size
from ..storage import DEFAULT_SETTINGS
from .theme import FONT_CHOICES, THEME_PRESETS, match_preset, normalize_color
from .widgets import Dialog, SearchBox, Table, alive, ask_text, confirm, message, popup_menu, run_bg, show_text


class CreateKeyDialog(Dialog):
    def __init__(self, parent, default_dir: str):
        super().__init__(parent, t("Create SSH-key"))
        b = self.body
        ttk.Label(b, text=t("Enter name:")).pack(anchor="w")
        self.name = tk.StringVar(value="vps_key")
        e = ttk.Entry(b, textvariable=self.name, width=44)
        e.pack(fill="x")
        ttk.Label(b, text=t("Enter Path: Default({path})", path=default_dir)).pack(anchor="w", pady=(8, 0))
        self.path = tk.StringVar(value=default_dir)
        row = ttk.Frame(b)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.path).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="...", width=3, command=self.browse).pack(side="left", padx=(4, 0))
        self.err = ttk.Label(b, text="", foreground="#d33", wraplength=380)
        self.err.pack(anchor="w", pady=(6, 0))
        self.buttons((t("Add"), self.submit, "Accent.TButton"), (t("Dismiss"), self.cancel, ""))
        self.bind("<Return>", lambda e: self.submit())
        e.focus_set()

    def browse(self) -> None:
        d = filedialog.askdirectory(parent=self)
        if d:
            self.path.set(d)

    def submit(self) -> None:
        if not self.name.get().strip():
            self.err.configure(text=t("Enter name:"))
            return
        self.ok((self.name.get().strip(), self.path.get().strip()))


class SettingsWindow(tk.Toplevel):
    def __init__(self, app, tab: int = 0):
        super().__init__(app.root)
        self.app = app
        self.storage = app.storage
        self.title(f"{APP_NAME}: {t('Settings')}")
        self.geometry("720x520")
        self.configure(bg=app.theme.bg)
        self.transient(app.root)

        top = ttk.Frame(self, padding=(10, 8, 10, 0))
        top.pack(fill="x")
        ttk.Label(top, text="⚙️ " + t("Settings"), style="Title.TLabel").pack(side="left")
        ttk.Button(top, text=t("About VPS-manager"), command=self.about).pack(side="right")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.tabs = []
        for label, builder in ((t("Application"), self.build_app), (t("Themes"), self.build_themes),
                               (t("Backup"), self.build_backup), (t("SSH-key manager"), self.build_keys)):
            f = ttk.Frame(self.nb, padding=14)
            self.nb.add(f, text=label)
            builder(f)
            self.tabs.append(f)
        self.nb.select(tab)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def current_tab(self) -> int:
        return self.nb.index(self.nb.select())

    # ---- Application ---------------------------------------------------------
    def build_app(self, f: ttk.Frame) -> None:
        s = self.app.settings
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=t("Language:")).grid(row=0, column=0, sticky="w", pady=6)
        self.lang_var = tk.StringVar(value="Russian" if s["language"] == "ru" else "English")
        lang = ttk.Combobox(f, textvariable=self.lang_var, values=list(LANGUAGES), state="readonly", width=16)
        lang.grid(row=0, column=1, sticky="w", pady=6)
        lang.bind("<<ComboboxSelected>>", lambda e: self.change_language())

        ttk.Label(f, text=t("Auto start:")).grid(row=1, column=0, sticky="w", pady=6)
        self.auto_var = tk.StringVar(value="on" if system.is_autostart_enabled() else "off")
        row = ttk.Frame(f)
        row.grid(row=1, column=1, sticky="w")
        ttk.Radiobutton(row, text=t("On"), value="on", variable=self.auto_var, command=self.change_autostart).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(row, text=t("Off"), value="off", variable=self.auto_var, command=self.change_autostart).pack(side="left")

        ttk.Label(f, text=t("Notifications:")).grid(row=2, column=0, sticky="w", pady=6)
        self.notif_var = tk.StringVar(value="on" if s.get("notifications", True) else "off")
        row = ttk.Frame(f)
        row.grid(row=2, column=1, sticky="w")
        ttk.Radiobutton(row, text=t("On"), value="on", variable=self.notif_var, command=self.change_notifications).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(row, text=t("Off"), value="off", variable=self.notif_var, command=self.change_notifications).pack(side="left")

        ttk.Label(f, text=t("CPU alert limit, %:")).grid(row=3, column=0, sticky="w", pady=6)
        self.cpu_var = tk.IntVar(value=int(s.get("cpu_alert", 90)))
        ttk.Spinbox(f, from_=10, to=100, textvariable=self.cpu_var, width=6, command=self.change_limits).grid(row=3, column=1, sticky="w")
        ttk.Label(f, text=t("RAM alert limit, %:")).grid(row=4, column=0, sticky="w", pady=6)
        self.ram_var = tk.IntVar(value=int(s.get("ram_alert", 90)))
        ttk.Spinbox(f, from_=10, to=100, textvariable=self.ram_var, width=6, command=self.change_limits).grid(row=4, column=1, sticky="w")
        for sb in f.grid_slaves(column=1):
            if isinstance(sb, ttk.Spinbox):
                sb.bind("<FocusOut>", lambda e: self.change_limits())
                sb.bind("<Return>", lambda e: self.change_limits())

        ttk.Button(f, text=t("Reset app"), command=self.reset_app).grid(row=5, column=0, sticky="w", pady=(24, 0))

    def change_language(self) -> None:
        code = LANGUAGES[self.lang_var.get()]
        self.app.settings["language"] = code
        self.storage.save_settings(self.app.settings)
        self.app.reapply(reopen_settings=0)

    def change_autostart(self) -> None:
        on = self.auto_var.get() == "on"
        try:
            system.set_autostart(on)
        except OSError as e:
            message(self, str(e), error=True)
            self.auto_var.set("off" if on else "on")
            return
        self.app.settings["autostart"] = on
        self.storage.save_settings(self.app.settings)

    def change_notifications(self) -> None:
        self.app.settings["notifications"] = self.notif_var.get() == "on"
        self.storage.save_settings(self.app.settings)

    def change_limits(self) -> None:
        try:
            self.app.settings["cpu_alert"] = max(10, min(100, int(self.cpu_var.get())))
            self.app.settings["ram_alert"] = max(10, min(100, int(self.ram_var.get())))
        except (tk.TclError, ValueError):
            return
        self.storage.save_settings(self.app.settings)
        sess = self.app.session
        if sess:
            sess.sampler.cpu_limit = self.app.settings["cpu_alert"]
            sess.sampler.ram_limit = self.app.settings["ram_alert"]

    def reset_app(self) -> None:
        if not confirm(self, t("Reset all settings to default?")):
            return
        try:
            system.set_autostart(False)
        except OSError:
            pass
        self.app.settings = self.storage.reset_settings()
        self.app.reapply(reopen_settings=0)

    # ---- Themes ----------------------------------------------------------------
    def build_themes(self, f: ttk.Frame) -> None:
        s = self.app.settings
        f.columnconfigure(1, weight=1)

        ttk.Label(f, text=t("Theme preset:")).grid(row=0, column=0, sticky="w", pady=6)
        presets_bar = ttk.Frame(f)
        presets_bar.grid(row=0, column=1, sticky="w", pady=6)
        current_preset = match_preset(s["bg_color"], s["fg_color"])
        icons = {"Dark (3x-ui)": "🌙 ", "Light (3x-ui)": "☀ ", "Midnight": "🌑 ", "Classic Light": "📄 "}
        self.preset_buttons: dict[str, ttk.Button] = {}
        for i, name in enumerate(THEME_PRESETS):
            btn = ttk.Button(
                presets_bar,
                text=icons.get(name, "") + t(name),
                style="Accent.TButton" if name == current_preset else "TButton",
                command=lambda n=name: self.select_preset(n),
            )
            btn.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 8), pady=(0, 6))
            self.preset_buttons[name] = btn

        ttk.Label(f, text=t("Font")).grid(row=1, column=0, sticky="w", pady=6)
        self.font_var = tk.StringVar(value=s["font"])
        ttk.Combobox(f, textvariable=self.font_var, values=FONT_CHOICES, state="readonly", width=24).grid(row=1, column=1, sticky="w")

        self.bg_var = tk.StringVar(value=s["bg_color"])
        self.fg_var = tk.StringVar(value=s["fg_color"])
        self.swatches = {}
        for r, (label, var) in enumerate(((t("Background color"), self.bg_var), (t("Font color"), self.fg_var)), start=2):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=6)
            box = ttk.Frame(f)
            box.grid(row=r, column=1, sticky="w")
            sw = tk.Label(box, width=3, relief="solid", bd=1, bg=normalize_color(var.get()) or "#ffffff")
            sw.pack(side="left", padx=(0, 6))
            ttk.Button(box, text=t("Choose..."), command=lambda v=var: self.choose(v)).pack(side="left", padx=(0, 10))
            ttk.Label(box, text=t("Color code")).pack(side="left", padx=(0, 4))
            e = ttk.Entry(box, textvariable=var, width=10)
            e.pack(side="left")
            self.swatches[id(var)] = sw
            var.trace_add("write", lambda *a, v=var, sw=sw: self._update_swatch(v, sw))
        self.theme_err = ttk.Label(f, text="", foreground="#d33")
        self.theme_err.grid(row=4, column=0, columnspan=2, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=5, column=0, columnspan=2, sticky="w", pady=(16, 0))
        ttk.Button(row, text=t("Apply"), style="Accent.TButton", command=self.apply_theme).pack(side="left")
        ttk.Button(row, text=t("Default"), command=self.theme_defaults).pack(side="left", padx=8)
        ttk.Button(f, text=t("Reset themes"), command=self.reset_theme).grid(row=6, column=0, sticky="w", pady=(20, 0))

    def select_preset(self, name: str) -> None:
        bg, fg = THEME_PRESETS[name]
        self.bg_var.set(bg)
        self.fg_var.set(fg)
        self.apply_theme()

    @staticmethod
    def _update_swatch(var: tk.StringVar, sw: tk.Label) -> None:
        c = normalize_color(var.get())
        if c:
            sw.configure(bg=c)

    def choose(self, var: tk.StringVar) -> None:
        rgb, hexcode = colorchooser.askcolor(color=normalize_color(var.get()) or "#ffffff", parent=self)
        if hexcode:
            var.set(hexcode)

    def theme_defaults(self) -> None:
        self.font_var.set(DEFAULT_SETTINGS["font"])
        self.bg_var.set(DEFAULT_SETTINGS["bg_color"])
        self.fg_var.set(DEFAULT_SETTINGS["fg_color"])

    def apply_theme(self) -> None:
        bg, fg = normalize_color(self.bg_var.get()), normalize_color(self.fg_var.get())
        if not bg or not fg:
            self.theme_err.configure(text=t("Invalid color code"))
            return
        self.app.settings.update({"font": self.font_var.get(), "bg_color": bg, "fg_color": fg})
        self.storage.save_settings(self.app.settings)
        self.app.reapply(reopen_settings=1)

    def reset_theme(self) -> None:
        if not confirm(self, t("Reset thems to default?")):
            return
        self.app.settings = self.storage.reset_theme()
        self.app.reapply(reopen_settings=1)

    # ---- Backup -----------------------------------------------------------------
    def build_backup(self, f: ttk.Frame) -> None:
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text=t("Create backup"), style="Accent.TButton", command=self.create_backup).pack(side="left")
        ttk.Button(bar, text=t("Import backup"), command=self.import_backup).pack(side="left", padx=8)
        ttk.Button(bar, text=t("Delete"), command=lambda: self.backup_action("delete")).pack(side="right")
        ttk.Button(bar, text=t("Restore"), command=lambda: self.backup_action("restore")).pack(side="right", padx=8)
        SearchBox(bar, lambda q: self.b_table.filter(q), width=16).pack(side="right", padx=8)
        self.b_table = Table(f, [("name", t("Name"), 200), ("created", t("Date create"), 110), ("size", t("Size"), 90)],
                             on_context=self.backup_ctx, anchor_map={"size": "e"})
        self.b_table.pack(fill="both", expand=True)
        self.reload_backups()

    def reload_backups(self) -> None:
        self.b_table.set_rows([(b["name"], (b["name"], b["created"], format_size(b["size"]))) for b in self.storage.list_backups()])

    def create_backup(self) -> None:
        import time
        default = "Backup-" + time.strftime("%Y%m%d-%H%M")
        name = ask_text(self, t("Enter name:"), default, ok_text=t("Add"),
                        validator=lambda v: None if v and not any(c in v for c in '\\/:*?"<>|') else t("Enter name:"))
        if not name:
            return
        try:
            self.storage.create_backup(name)
        except (OSError, ValueError) as e:
            message(self, t("Already exists: {name}", name=name) if isinstance(e, FileExistsError) else str(e), error=True)
        self.reload_backups()

    def import_backup(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("Backup", "*.zip"), ("All", "*.*")])
        if not path:
            return
        try:
            self.storage.import_backup(path)
        except (OSError, ValueError) as e:
            message(self, str(e), error=True)
        self.reload_backups()

    def backup_ctx(self, ev, name) -> None:
        if name:
            popup_menu(self, ev, [(t("Restore"), lambda: self.backup_action("restore")),
                                  (t("Delete"), lambda: self.backup_action("delete"))])

    def backup_action(self, action: str) -> None:
        name = self.b_table.selected()
        if not name:
            return
        if action == "delete":
            if confirm(self, t("Delete backup \"{name}\"?", name=name)):
                self.storage.delete_backup(name)
                self.reload_backups()
        else:
            if confirm(self, t("Restore backup \"{name}\"? Current data will be replaced.", name=name)):
                try:
                    self.storage.restore_backup(name)
                except (OSError, ValueError) as e:
                    message(self, str(e), error=True)
                    return
                self.app.settings = self.storage.get_settings()
                self.app.reapply(reopen_settings=2)
                message(self.app.root, t("Backup restored. Settings were reloaded."))

    # ---- SSH keys -----------------------------------------------------------------
    def build_keys(self, f: ttk.Frame) -> None:
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text=t("Create SSH-key"), style="Accent.TButton", command=self.create_key).pack(side="left")
        ttk.Button(bar, text=t("Import SSH-key"), command=self.import_key).pack(side="left", padx=8)
        ttk.Button(bar, text=t("Delete"), command=self.delete_key).pack(side="right")
        ttk.Button(bar, text=t("Public key"), command=self.show_public).pack(side="right", padx=8)
        SearchBox(bar, lambda q: self.k_table.filter(q), width=16).pack(side="right", padx=8)
        self.k_table = Table(f, [("name", t("Key name"), 130), ("added", t("Date added"), 90), ("path", t("File / Fingerprint"), 330)],
                             on_context=lambda ev, iid: iid and popup_menu(self, ev, [
                                 (t("Public key"), self.show_public), (t("Delete"), self.delete_key)]))
        self.k_table.pack(fill="both", expand=True)
        self.reload_keys()

    def reload_keys(self) -> None:
        self.k_table.set_rows([(k["id"], (k["name"], k["added"], f"{k['path']}   {k.get('fingerprint', '')}"))
                               for k in self.storage.list_keys()])

    def create_key(self) -> None:
        default_dir = sshkeys.default_key_dir(self.storage.keys_dir)
        res = CreateKeyDialog(self, default_dir).show()
        if not res:
            return
        name, folder = res

        def fn():
            return sshkeys.generate_key(name, folder or default_dir)

        def ok(r):
            path, fp, pub = r
            self.storage.add_key(name, path, fp)
            self.reload_keys()
            self.show_pub_text(name, pub)

        def err(e):
            message(self, t("Already exists: {name}", name=str(e)) if isinstance(e, FileExistsError) else str(e), error=True)

        run_bg(self, fn, ok, err)

    def import_key(self) -> None:
        path = filedialog.askopenfilename(parent=self, title=t("Import SSH-key"))
        if not path:
            return
        try:
            name, fp = sshkeys.import_key(path)
        except Exception as e:
            message(self, str(e), error=True)
            return
        self.storage.add_key(name, path, fp)
        self.reload_keys()

    def delete_key(self) -> None:
        kid = self.k_table.selected()
        key = kid and self.storage.get_key(kid)
        if key and confirm(self, t("Delete SSH-key \"{name}\" from the list? The key file stays on disk.", name=key["name"])):
            self.storage.delete_key(kid)
            self.reload_keys()

    def show_public(self) -> None:
        kid = self.k_table.selected()
        key = kid and self.storage.get_key(kid)
        if not key:
            return
        try:
            pub = sshkeys.public_line(sshkeys.load_private_key(key["path"]), key["name"])
        except Exception as e:
            pubfile = key["path"] + ".pub"
            if os.path.exists(pubfile):
                pub = open(pubfile, encoding="utf-8").read().strip()
            else:
                message(self, str(e), error=True)
                return
        self.show_pub_text(key["name"], pub)

    def show_pub_text(self, name: str, pub: str) -> None:
        dlg = Dialog(self, f"{t('Public key')}: {name}", resizable=True)
        ttk.Label(dlg.body, text=t("Public key (add it to ~/.ssh/authorized_keys on the server):"), wraplength=460).pack(anchor="w")
        box = tk.Text(dlg.body, height=6, width=64, wrap="char", font="TkFixedFont")
        box.insert("1.0", pub)
        box.pack(fill="both", expand=True, pady=6)

        def copy() -> None:
            self.clipboard_clear()
            self.clipboard_append(pub)

        dlg.buttons((t("Close"), dlg.cancel, "Accent.TButton"), (t("Copy"), copy, ""))
        dlg.show()

    # ---- About ----------------------------------------------------------------------
    def about(self) -> None:
        dlg = Dialog(self, t("About VPS-manager"))
        ttk.Label(dlg.body, text=APP_NAME, style="Title.TLabel").pack(anchor="w")
        ttk.Label(dlg.body, text=f"{t('Version')}: {__version__}").pack(anchor="w", pady=(2, 8))
        ttk.Label(dlg.body, text=t("Remote VPS management over SSH: files, monitoring, firewall, services, scripts and cron."),
                  wraplength=380, justify="left").pack(anchor="w")
        ttk.Label(dlg.body, text=f"{t('Settings')}: {self.storage.root}", style="Muted.TLabel", wraplength=380).pack(anchor="w", pady=(8, 0))
        dlg.buttons((t("Close"), dlg.cancel, "Accent.TButton"))
        dlg.show()
