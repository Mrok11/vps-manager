"""Scripts library page."""
from __future__ import annotations

from tkinter import filedialog, ttk

from ...i18n import t
from ...remote import files as rfiles
from ...remote.logs import classify
from ..widgets import OutputWindow, SearchBox, Table, ask_text, confirm, message, popup_menu, post, run_bg
from .base import Page
from .editor import EditorWindow

SCRIPT_LOG = "/var/log/script.log"


class ScriptsPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.storage = app.storage
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        SearchBox(bar, lambda q: self.table.filter(q), width=20).pack(side="left")
        ttk.Button(bar, text=t("Add new script"), style="Accent.TButton", command=self.add).pack(side="right")
        ttk.Button(bar, text=t("Import"), command=self.import_script).pack(side="right", padx=6)

        self.table = Table(self, [("name", t("Name"), 240), ("modified", t("Date modified"), 110),
                                  ("type", t("Type"), 70), ("size", t("Size"), 80)],
                           on_context=self.context, on_double=self.edit, anchor_map={"size": "e"})
        self.table.pack(fill="both", expand=True)
        self.status_bar().pack(fill="x", pady=(6, 0))

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        rows = [(s["name"], ("🗎 " + s["name"], s["modified"], s["type"], rfiles.format_size(s["size"])))
                for s in self.storage.list_scripts()]
        self.table.set_rows(rows)

    # actions -----------------------------------------------------------------
    def _name_ok(self, v: str) -> str | None:
        if not v:
            return t("Enter script name:")
        if "/" in v or "\\" in v:
            return "/ \\ are not allowed"
        return None

    def add(self) -> None:
        name = ask_text(self, t("Enter script name:"), "script.sh", ok_text=t("Add"), validator=self._name_ok)
        if not name:
            return
        name = self.storage.new_script_name(name)
        if self.storage.script_exists(name):
            message(self, t("Already exists: {name}", name=name), error=True)
            return
        self.storage.write_script(name, "#!/bin/bash\n\n")
        self.reload()
        self.edit(name)

    def import_script(self) -> None:
        paths = filedialog.askopenfilenames(parent=self.winfo_toplevel(),
                                            filetypes=[("Scripts", "*.sh *.bash"), ("All", "*.*")])
        for p in paths:
            try:
                self.storage.import_script(p)
            except OSError as e:
                message(self, str(e), error=True)
        self.reload()

    def edit(self, name: str) -> None:
        text = self.storage.read_script(name)
        doc = rfiles.TextDoc(text, "utf-8", "LF")

        def save(d: rfiles.TextDoc) -> None:
            self.storage.write_script(name, d.text)

        EditorWindow(self.app, name, doc, save, on_saved=lambda: post(self.reload))

    def rename(self, name: str) -> None:
        new = ask_text(self, t("Rename to:"), name, ok_text=t("Rename"), validator=self._name_ok)
        if not new or new == name:
            return
        try:
            self.storage.rename_script(name, new)
        except OSError:
            message(self, t("Already exists: {name}", name=new), error=True)
        self.reload()

    def delete(self, name: str) -> None:
        if confirm(self, t("Delete script \"{name}\"?", name=name)):
            self.storage.delete_script(name)
            self.reload()

    def run(self, name: str) -> None:
        if not confirm(self, t("Run \"{name}\" on the server?", name=name)):
            return
        text = self.storage.read_script(name)
        win = OutputWindow(self, f"{t('Script output')}: {name}")
        conn = self.conn

        def fn():
            code = conn.run_script(text, lambda l: post(lambda l=l: win.append(l, "bad" if classify(l) == "Error" else "")),
                                   sudo=False)
            conn.log_event(SCRIPT_LOG, "info" if code == 0 else "error", f"script {name} finished with exit code {code}")
            return code

        run_bg(win, fn, win.finish, lambda e: (win.append(str(e), "bad"), win.finish(-1)))

    def context(self, ev, name: str | None) -> None:
        if not name:
            popup_menu(self, ev, [(t("Add new script"), self.add), (t("Import"), self.import_script)])
            return
        popup_menu(self, ev, [
            (t("Run"), lambda: self.run(name)),
            (t("Edit"), lambda: self.edit(name)),
            (t("Rename"), lambda: self.rename(name)),
            None,
            (t("Delete"), lambda: self.delete(name)),
        ])
