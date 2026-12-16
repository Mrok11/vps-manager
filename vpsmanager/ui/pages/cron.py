"""Visual Cron scheduler page."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...i18n import t
from ...remote import cron as rcron
from ...remote.logs import classify
from ..widgets import Dialog, OutputWindow, SearchBox, Table, confirm, message, popup_menu, post, run_bg
from .base import Page


class TaskDialog(Dialog):
    def __init__(self, parent, scripts: list[str], task: rcron.Task | None = None):
        super().__init__(parent, t("Edit task") if task else t("Add new task"))
        b = self.body
        ttk.Label(b, text=t("Name:")).pack(anchor="w")
        self.name = tk.StringVar(value=task.name if task else "")
        ttk.Entry(b, textvariable=self.name, width=34).pack(fill="x")
        ttk.Label(b, text=t("Time: HH:MM")).pack(anchor="w", pady=(8, 0))
        self.time = tk.StringVar(value=task.time if task else "03:00")
        ttk.Entry(b, textvariable=self.time, width=10).pack(anchor="w")
        ttk.Label(b, text=t("Link on script")).pack(anchor="w", pady=(8, 0))
        initial = ""
        if task:
            initial = task.command
        self.script = tk.StringVar(value=initial)
        self.combo = ttk.Combobox(b, textvariable=self.script, values=scripts, width=34)
        self.combo.pack(fill="x")
        ttk.Label(b, text="library script  |  /remote/path/script.sh", style="Muted.TLabel").pack(anchor="w")
        self.err = ttk.Label(b, text="", foreground="#d33", wraplength=320)
        self.err.pack(anchor="w", pady=(6, 0))
        self.scripts = scripts
        self.buttons((t("Save") if task else t("Add task"), self.submit, "Accent.TButton"), (t("Dismiss"), self.cancel, ""))
        self.bind("<Return>", lambda e: self.submit())

    def submit(self) -> None:
        try:
            name = rcron.validate_name(self.name.get())
            rcron.validate_time(self.time.get())
        except ValueError as e:
            self.err.configure(text=t(str(e)))
            return
        script = self.script.get().strip()
        if not script:
            self.err.configure(text=t("Select a script"))
            return
        h, m = rcron.validate_time(self.time.get())
        self.ok((name, f"{h:02d}:{m:02d}", script))


class CronPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.cron = rcron.Cron(self.conn)
        self.tasks: list[rcron.Task] = []
        self.loaded = False

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        SearchBox(bar, lambda q: self.table.filter(q), width=20).pack(side="left")
        ttk.Button(bar, text=t("Add new task"), style="Accent.TButton", command=self.add).pack(side="right")
        ttk.Button(bar, text=t("Refresh"), command=self.reload).pack(side="right", padx=6)

        self.table = Table(self, [("name", t("Name"), 180), ("time", t("Schedule"), 80), ("status", t("Status"), 100),
                                  ("script", t("Link script"), 260)],
                           on_context=self.context, on_double=self.toggle)
        self.table.pack(fill="both", expand=True)
        self.status_bar().pack(fill="x", pady=(6, 0))

    def on_show(self) -> None:
        if not self.loaded:
            self.loaded = True
            self.reload()

    def reload(self) -> None:
        self.set_status(t("Loading..."))

        def ok(tasks):
            self.tasks = tasks
            self.table.set_rows([
                (tk_.name, (tk_.name, tk_.time, ("🟢 " + t("Active")) if tk_.active else ("🔴 " + t("Inactive")), tk_.command))
                for tk_ in tasks])
            self.set_status("")

        self.bg(self.cron.list, ok)

    def task(self, name: str) -> rcron.Task | None:
        return next((x for x in self.tasks if x.name == name), None)

    # actions -----------------------------------------------------------------
    def _library(self) -> list[str]:
        return [s["name"] for s in self.app.storage.list_scripts()]

    def _resolve_command(self, script: str) -> str:
        """Library script -> uploaded to the server; anything else is a remote path."""
        if "/" not in script and self.app.storage.script_exists(script):
            return self.cron.upload_script(script, self.app.storage.read_script(script))
        if not script.startswith("/") and not script.startswith("~"):
            raise ValueError(t("Select a script"))
        return script

    def add(self) -> None:
        res = TaskDialog(self, self._library()).show()
        if not res:
            return
        name, time_, script = res
        if self.task(name):
            message(self, t("Task name must be unique"), error=True)
            return
        self.set_status(t("Working..."))

        def fn():
            cmd = self._resolve_command(script)
            self.cron.save(self.tasks + [rcron.Task(name, time_, cmd, True)])

        self.bg(fn, lambda _: self.reload())

    def edit(self, name: str) -> None:
        old = self.task(name)
        if not old:
            return
        res = TaskDialog(self, self._library(), old).show()
        if not res:
            return
        new_name, time_, script = res
        if new_name != name and self.task(new_name):
            message(self, t("Task name must be unique"), error=True)
            return
        self.set_status(t("Working..."))

        def fn():
            cmd = old.command if script == old.command else self._resolve_command(script)
            tasks = [rcron.Task(new_name, time_, cmd, old.active) if x.name == name else x for x in self.tasks]
            self.cron.save(tasks)

        self.bg(fn, lambda _: self.reload())

    def toggle(self, name: str) -> None:
        old = self.task(name)
        if not old:
            return
        tasks = [rcron.Task(x.name, x.time, x.command, not x.active) if x.name == name else x for x in self.tasks]
        self.set_status(t("Working..."))
        self.bg(lambda: self.cron.save(tasks), lambda _: self.reload())

    def delete(self, name: str) -> None:
        if not confirm(self, t("Delete task \"{name}\"?", name=name)):
            return
        tasks = [x for x in self.tasks if x.name != name]
        self.set_status(t("Working..."))
        self.bg(lambda: self.cron.save(tasks), lambda _: self.reload())

    def run_now(self, name: str) -> None:
        task = self.task(name)
        if not task:
            return
        win = OutputWindow(self, f"{t('Script output')}: {name}")

        def fn():
            return self.cron.run_now(task, lambda l: post(lambda l=l: win.append(l, "bad" if classify(l) == "Error" else "")))

        run_bg(win, fn, win.finish, lambda e: (win.append(str(e), "bad"), win.finish(-1)))

    def context(self, ev, name: str | None) -> None:
        if not name:
            popup_menu(self, ev, [(t("Add new task"), self.add), (t("Refresh"), self.reload)])
            return
        task = self.task(name)
        popup_menu(self, ev, [
            (t("Edit"), lambda: self.edit(name)),
            (t("Off") if task and task.active else t("On"), lambda: self.toggle(name)),
            (t("Run now"), lambda: self.run_now(name)),
            None,
            (t("Delete"), lambda: self.delete(name)),
        ])
