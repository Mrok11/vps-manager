"""Folder page: SFTP file manager."""
from __future__ import annotations

import os
import posixpath
import stat
import tkinter as tk
from tkinter import filedialog, ttk

from ...i18n import t
from ...remote import files as rfiles
from ...remote.perf import human_bytes, parse_df
from ...ssh import SSHError
from ..widgets import SearchBox, Table, ask_text, confirm, message
from .base import Page
from .editor import EditorWindow


class FilesPage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.path = "/"
        self.entries: dict[str, rfiles.Entry] = {}
        self.history: list[str] = []
        self.loaded = False

        # left: disks
        left = ttk.Frame(self, width=190)
        left.pack(side="left", fill="y", padx=(0, 10))
        left.pack_propagate(False)
        ttk.Label(left, text=t("Disks"), style="Head.TLabel").pack(anchor="w", pady=(0, 6))
        self.disks_box = ttk.Frame(left)
        self.disks_box.pack(fill="x")

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="←", width=3, style="Icon.TButton", command=self.go_back).pack(side="left")
        ttk.Button(bar, text="↑", width=3, style="Icon.TButton", command=self.go_up).pack(side="left", padx=(4, 8))
        ttk.Label(bar, text=t("Path") + ":").pack(side="left")
        self.path_var = tk.StringVar(value="/")
        pe = ttk.Entry(bar, textvariable=self.path_var)
        pe.pack(side="left", fill="x", expand=True, padx=6)
        pe.bind("<Return>", lambda e: self.open_path(self.path_var.get()))
        self.search = SearchBox(bar, lambda q: self.table.filter(q), width=16)
        self.search.pack(side="left", padx=6)
        ttk.Button(bar, text="⟳", width=3, style="Icon.TButton", command=self.refresh).pack(side="left")

        self.table = Table(right, [("name", t("Name"), 260), ("modified", t("Date modified"), 130),
                                   ("type", t("Type"), 90), ("size", t("Size"), 80)],
                           on_context=self.context, on_double=self.activate,
                           anchor_map={"size": "e"})
        self.table.pack(fill="both", expand=True)
        self.status_bar(right).pack(fill="x", pady=(6, 0))

    # lifecycle ---------------------------------------------------------
    def on_show(self) -> None:
        if not self.loaded:
            self.loaded = True

            def fn():
                return rfiles.home_dir(self.conn)

            self.bg(fn, lambda home: self.open_path(home, push=False))
            self.load_disks()

    def load_disks(self) -> None:
        def fn():
            return parse_df(self.conn.run(
                "df -P -B1 -x tmpfs -x devtmpfs -x squashfs -x overlay -x efivarfs 2>/dev/null").out)

        def ok(disks):
            for w in self.disks_box.winfo_children():
                w.destroy()
            for d in disks:
                f = ttk.Frame(self.disks_box, style="Card.TFrame", padding=6)
                f.pack(fill="x", pady=3)
                ttk.Label(f, text=f"💾 {d.name}", style="Card.TLabel", font="TkHeadingFont").pack(anchor="w")
                ttk.Label(f, text=t("{free} free of {size}", free=human_bytes(d.free), size=human_bytes(d.size)),
                          style="Card.TLabel").pack(anchor="w")
                bar = ttk.Progressbar(f, maximum=100, value=d.usage)
                bar.pack(fill="x", pady=(4, 0))
                for w in (f, *f.winfo_children()):
                    w.bind("<Button-1>", lambda e, m=d.mount: self.open_path(m))

        self.bg(fn, ok, lambda e: None)

    # navigation --------------------------------------------------------
    def open_path(self, path: str, push: bool = True) -> None:
        path = rfiles.norm(path)
        self.set_status(t("Loading..."))

        def fn():
            return rfiles.list_dir(self.conn, path)

        def ok(entries):
            if push and self.path != path:
                self.history.append(self.path)
            self.path = path
            self.path_var.set(path)
            self.entries = {e.name: e for e in entries}
            self.table.set_rows([
                (e.name, (("🗁 " if e.is_dir else "🗎 ") + e.name, e.modified, e.type_label,
                          "" if e.is_dir else rfiles.format_size(e.size)))
                for e in entries])
            self.set_status("" if entries else t("Folder is empty"))

        def err(e):
            self.path_var.set(self.path)
            self.show_error(e)

        self.bg(fn, ok, err)

    def refresh(self) -> None:
        self.open_path(self.path, push=False)
        self.load_disks()

    def go_back(self) -> None:
        if self.history:
            self.open_path(self.history.pop(), push=False)

    def go_up(self) -> None:
        self.open_path(rfiles.parent(self.path))

    def full(self, name: str) -> str:
        return posixpath.join(self.path, name)

    def activate(self, name: str) -> None:
        e = self.entries.get(name)
        if not e:
            return
        if e.is_dir:
            self.open_path(self.full(name))
        else:
            self.edit(name)

    # editing -----------------------------------------------------------
    def edit(self, name: str, path: str | None = None) -> None:
        path = path or self.full(name)
        self.set_status(t("Loading..."))

        def ok(doc):
            self.set_status("")
            EditorWindow(self.app, name, doc, lambda d: rfiles.write_text_file(self.conn, path, d),
                         on_saved=self.refresh)

        self.bg(lambda: rfiles.read_text_file(self.conn, path), ok)

    # context menu --------------------------------------------------------
    def context(self, ev, name: str | None) -> None:
        m = tk.Menu(self, tearoff=0)
        new = tk.Menu(m, tearoff=0)
        new.add_command(label=t("File"), command=lambda: self.new_file(target=name))
        new.add_command(label=t("Folder"), command=lambda: self.new_folder(target=name))
        if name:
            m.add_command(label=t("Open"), command=lambda: self.activate(name))
            m.add_separator()
        m.add_cascade(label=t("New") + "  →", menu=new)
        m.add_command(label=t("Upload"), command=self.upload)
        if name:
            m.add_separator()
            m.add_command(label=t("Download"), command=lambda: self.download(name))
            m.add_command(label=t("Rename"), command=lambda: self.rename(name))
            protected = rfiles.is_protected(self.full(name))
            m.add_command(label=t("Delete"), command=lambda: self.delete(name),
                          state="disabled" if protected else "normal")
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    def _check_free(self, name: str) -> bool:
        if name in self.entries:
            message(self, t("Already exists: {name}", name=name), error=True)
            return False
        return True

    def _validate_name(self, v: str) -> str | None:
        if not v:
            return t("Enter name:")
        if "/" in v or "\\" in v:
            return "/ \\ are not allowed"
        return None

    def _target_dir(self, target: str | None, kind: str) -> str | None:
        """Resolves destination folder for New -> File/Folder; shows an error if target is a file."""
        if not target:
            return self.path
        entry = self.entries.get(target)
        if entry is None:
            return self.path
        if not entry.is_dir:
            key = ("Cannot create a folder inside a file: {name}" if kind == "folder"
                   else "Cannot create a file inside a file: {name}")
            message(self, t(key, name=target), error=True)
            return None
        return self.full(target)

    def new_file(self, target: str | None = None) -> None:
        base_dir = self._target_dir(target, "file")
        if base_dir is None:
            return
        name = ask_text(self, t("Enter name.type(default: txt):"), "new_file", ok_text=t("Add"),
                        validator=self._validate_name)
        if not name:
            return
        if "." not in name:
            name += ".txt"
        if base_dir == self.path and not self._check_free(name):
            return
        path = posixpath.join(base_dir, name)

        def fn():
            if rfiles.exists(self.conn, path):
                raise SSHError(t("Already exists: {name}", name=name))
            rfiles.create_file(self.conn, path)

        def ok(_):
            self.refresh()
            self.edit(name, path=path)

        self.bg(fn, ok)

    def new_folder(self, target: str | None = None) -> None:
        base_dir = self._target_dir(target, "folder")
        if base_dir is None:
            return
        name = ask_text(self, t("Enter folder name:"), "new_folder", ok_text=t("Add"), validator=self._validate_name)
        if not name:
            return
        if base_dir == self.path and not self._check_free(name):
            return
        path = posixpath.join(base_dir, name)

        def fn():
            if rfiles.exists(self.conn, path):
                raise SSHError(t("Already exists: {name}", name=name))
            rfiles.mkdir(self.conn, path)

        self.bg(fn, lambda _: self.refresh())

    def rename(self, name: str) -> None:
        path = self.full(name)
        if rfiles.is_protected(path):
            message(self, t("Protected system path: {path}", path=path), error=True)
            return
        new = ask_text(self, t("Rename to:"), name, ok_text=t("Rename"), validator=self._validate_name)
        if not new or new == name or not self._check_free(new):
            return
        self.bg(lambda: rfiles.rename(self.conn, path, self.full(new)), lambda _: self.refresh())

    def delete(self, name: str) -> None:
        path = self.full(name)
        if rfiles.is_protected(path):
            message(self, t("Protected system path: {path}", path=path), error=True)
            return
        if not confirm(self, t("Delete \"{name}\"?", name=name)):
            return
        is_dir = self.entries[name].is_dir
        self.bg(lambda: rfiles.delete(self.conn, path, is_dir), lambda _: self.refresh())

    # transfers ------------------------------------------------------------
    def upload(self) -> None:
        files = filedialog.askopenfilenames(parent=self.winfo_toplevel())
        if not files:
            return
        target = self.path

        def fn():
            for i, f in enumerate(files, 1):
                name = os.path.basename(f)
                self.app.post(lambda n=name, i=i: self.set_status(f"↑ {n} ({i}/{len(files)})"))
                rfiles.upload(self.conn, f, posixpath.join(target, name))
            return len(files)

        def ok(n):
            self.set_status(t("Uploaded: {name}", name=f"{n}"))
            self.refresh()

        self.bg(fn, ok)

    def download(self, name: str) -> None:
        e = self.entries[name]
        remote = self.full(name)
        if e.is_dir:
            dest = filedialog.askdirectory(parent=self.winfo_toplevel())
            if not dest:
                return
            local = os.path.join(dest, name)
        else:
            local = filedialog.asksaveasfilename(parent=self.winfo_toplevel(), initialfile=name)
            if not local:
                return
        self.set_status(f"↓ {name}")

        def fn():
            if e.is_dir:
                self._download_dir(remote, local)
            else:
                rfiles.download(self.conn, remote, local)

        self.bg(fn, lambda _: self.set_status(t("Downloaded: {name}", name=name)))

    def _download_dir(self, remote: str, local: str) -> None:
        os.makedirs(local, exist_ok=True)
        for e in rfiles.list_dir(self.conn, remote):
            r, l = posixpath.join(remote, e.name), os.path.join(local, e.name)
            if e.is_dir:
                self._download_dir(r, l)
            else:
                rfiles.download(self.conn, r, l)
