"""Built-in text editor for remote configs and scripts."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...i18n import t
from ...remote import files as rfiles
from ..widgets import Dialog, alive, confirm, message, run_bg


class EditorWindow(tk.Toplevel):
    """Editor with line numbers, find, encoding / EOL selection and Save."""

    def __init__(self, app, title: str, doc: rfiles.TextDoc, save_fn, on_saved=None):
        super().__init__(app.root)
        self.app = app
        self.save_fn = save_fn
        self.on_saved = on_saved
        self.doc = doc
        self.dirty = False
        self._toast_after: str | None = None
        self.title(f"VPS-manager: {title}")
        self.geometry("820x560")
        self.configure(bg=app.theme.bg)
        self.protocol("WM_DELETE_WINDOW", self.close)

        top = ttk.Frame(self, padding=(8, 6))
        top.pack(fill="x")
        ttk.Button(top, text="←", width=3, style="Icon.TButton", command=self.close).pack(side="left")
        ttk.Label(top, text="🔎").pack(side="left", padx=(12, 4))
        self.find_var = tk.StringVar()
        self.find_entry = ttk.Entry(top, textvariable=self.find_var, width=22)
        self.find_entry.pack(side="left")
        self.find_entry.bind("<Return>", lambda e: self.find_next())
        ttk.Button(top, text=t("Find next"), command=self.find_next).pack(side="left", padx=4)

        ttk.Button(top, text=t("Save"), style="Accent.TButton", command=self.save).pack(side="right")
        self.eol_var = tk.StringVar(value=doc.eol)
        ttk.Combobox(top, textvariable=self.eol_var, values=["LF", "CRLF"], width=6, state="readonly").pack(side="right", padx=6)
        self.enc_var = tk.StringVar(value=doc.encoding.upper())
        ttk.Combobox(top, textvariable=self.enc_var, values=["UTF-8", "CP1251"], width=8, state="readonly").pack(side="right")

        mid = ttk.Frame(self)
        mid.pack(fill="both", expand=True, padx=8)
        th = app.theme
        self.numbers = tk.Text(mid, width=5, padx=4, takefocus=0, border=0, bg=th.side_bg, fg=th.muted,
                               font="TkFixedFont", state="disabled", cursor="arrow", wrap="none",
                               highlightthickness=0)
        self.numbers.pack(side="left", fill="y")
        self.text = tk.Text(mid, undo=True, wrap="none", font="TkFixedFont", padx=6)
        ysb = ttk.Scrollbar(mid, orient="vertical", command=self._yview)
        xsb = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=self._on_yscroll, xscrollcommand=xsb.set)
        ysb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        xsb.pack(fill="x", padx=8)
        self._ysb = ysb
        self.text.tag_configure("found", background=th.accent, foreground="#ffffff")

        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel", padding=(10, 4)).pack(fill="x")

        # Bottom-right floating toast badge shown on successful save
        self.toast_badge = tk.Label(
            self,
            text="",
            bg=th.accent,
            fg="#ffffff",
            font="TkHeadingFont",
            padx=14,
            pady=7,
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground="#00c49f",
            cursor="hand2",
        )
        self.toast_badge.bind("<Button-1>", lambda e: self._hide_toast())

        self.text.insert("1.0", doc.text)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._refresh_numbers()
        self.text.bind("<<Modified>>", self._modified)
        self.text.bind("<KeyRelease>", lambda e: self._refresh_numbers())
        self.bind("<Control-s>", lambda e: (self.save(), "break")[1])
        self.bind("<Control-f>", lambda e: (self.find_entry.focus_set(), "break")[1])
        self.text.focus_set()

    # scrolling ----------------------------------------------------------
    def _yview(self, *args) -> None:
        self.text.yview(*args)
        self.numbers.yview(*args)

    def _on_yscroll(self, first, last) -> None:
        self._ysb.set(first, last)
        self.numbers.yview_moveto(first)

    def _refresh_numbers(self) -> None:
        lines = int(self.text.index("end-1c").split(".")[0])
        shown = int(self.numbers.index("end-1c").split(".")[0]) if self.numbers.get("1.0", "end-1c") else 0
        if shown == lines:
            return
        self.numbers.configure(state="normal")
        self.numbers.delete("1.0", "end")
        self.numbers.insert("1.0", "\n".join(str(i) for i in range(1, lines + 1)))
        self.numbers.tag_configure("r", justify="right")
        self.numbers.tag_add("r", "1.0", "end")
        self.numbers.configure(state="disabled")
        self.numbers.yview_moveto(self.text.yview()[0])

    def _modified(self, _e=None) -> None:
        if self.text.edit_modified():
            self.dirty = True
            self.status.set("● " + t("Save"))
            self._refresh_numbers()
            self.text.edit_modified(False)

    # actions -------------------------------------------------------------
    def find_next(self) -> None:
        needle = self.find_var.get()
        self.text.tag_remove("found", "1.0", "end")
        if not needle:
            return
        start = self.text.index("insert+1c") if self.text.tag_ranges("sel") else self.text.index("insert")
        pos = self.text.search(needle, start, stopindex="end", nocase=True)
        if not pos:
            pos = self.text.search(needle, "1.0", stopindex="end", nocase=True)
        if not pos:
            self.status.set(t("Not found"))
            return
        end = f"{pos}+{len(needle)}c"
        self.text.tag_add("found", pos, end)
        self.text.mark_set("insert", pos)
        self.text.see(pos)
        self.text.tag_remove("sel", "1.0", "end")
        self.text.tag_add("sel", pos, end)
        self.status.set("")

    def _show_toast(self, text: str, ms: int = 3000) -> None:
        if not alive(self):
            return
        if self._toast_after is not None:
            try:
                self.after_cancel(self._toast_after)
            except tk.TclError:
                pass
            self._toast_after = None
        self.toast_badge.configure(text="✔  " + text)
        self.toast_badge.place(relx=1.0, rely=1.0, x=-18, y=-34, anchor="se")
        self.toast_badge.lift()
        self._toast_after = self.after(ms, self._hide_toast)

    def _hide_toast(self) -> None:
        self._toast_after = None
        if alive(self):
            self.toast_badge.place_forget()

    def save(self) -> None:
        enc = self.enc_var.get().lower()
        doc = rfiles.TextDoc(self.text.get("1.0", "end-1c"), enc, self.eol_var.get())
        self.status.set(t("Working..."))

        def fn():
            self.save_fn(doc)

        def ok(_):
            self.dirty = False
            self.status.set("✔ " + t("Data saved"))
            self._show_toast(t("Data saved"))
            if self.on_saved:
                self.on_saved()

        def err(e):
            self.status.set("")
            message(self, str(e), error=True)

        run_bg(self, fn, ok, err)

    def close(self) -> None:
        if self.dirty and not confirm(self, t("Unsaved changes will be lost. Close the editor?")):
            return
        if self._toast_after is not None:
            try:
                self.after_cancel(self._toast_after)
            except tk.TclError:
                pass
        self.destroy()
