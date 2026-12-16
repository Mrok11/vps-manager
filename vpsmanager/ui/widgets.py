"""Reusable widgets and dialogs."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
import traceback
from tkinter import ttk
from typing import Any, Callable, Iterable, Sequence

from ..i18n import t
from .theme import Theme


# ---------------------------------------------------------------- UI bus
class UIBus:
    """Marshals results of background threads into the Tk main loop."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._after_id: str | None = None
        self._stopped = False
        self._poll()

    def post(self, fn: Callable[[], None]) -> None:
        if not self._stopped:
            self.q.put(fn)

    def stop(self) -> None:
        self._stopped = True
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _poll(self) -> None:
        if self._stopped:
            return
        try:
            for _ in range(200):
                fn = self.q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        if not self._stopped:
            try:
                self._after_id = self.root.after(40, self._poll)
            except tk.TclError:
                self._after_id = None


_bus: UIBus | None = None


def set_bus(bus: UIBus) -> None:
    global _bus
    _bus = bus


def post(fn: Callable[[], None]) -> None:
    if _bus is not None:
        _bus.post(fn)


def alive(widget: tk.Misc | None) -> bool:
    try:
        return widget is not None and bool(widget.winfo_exists())
    except tk.TclError:
        return False


def run_bg(owner: tk.Misc | None, fn: Callable[[], Any], on_ok: Callable[[Any], None] | None = None,
           on_err: Callable[[Exception], None] | None = None) -> threading.Thread:
    """Runs fn in a thread; callbacks are executed in the UI thread only if `owner` still exists."""
    def work() -> None:
        try:
            result = fn()
        except Exception as e:  # noqa: BLE001 - any failure is shown to the user
            if on_err is not None:
                post(lambda e=e: on_err(e) if (owner is None or alive(owner)) else None)
            else:
                traceback.print_exc()
            return
        if on_ok is not None:
            post(lambda: on_ok(result) if (owner is None or alive(owner)) else None)

    th = threading.Thread(target=work, daemon=True)
    th.start()
    return th


# ---------------------------------------------------------------- dialogs
def center(win: tk.Toplevel, parent: tk.Misc | None) -> None:
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    if parent is not None and alive(parent):
        parent = parent.winfo_toplevel()
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
    else:
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 2
    win.geometry(f"+{max(0, x)}+{max(0, y)}")


class Dialog(tk.Toplevel):
    """Modal dialog base class."""

    def __init__(self, parent: tk.Misc, title: str, resizable: bool = False):
        super().__init__(parent)
        self.parent = parent
        self.result: Any = None
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(resizable, resizable)
        self.configure(bg=ttk.Style().lookup("TFrame", "background") or "#151f31")
        self.body = ttk.Frame(self, padding=14)
        self.body.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())

    def buttons(self, *specs: tuple[str, Callable[[], None], str]) -> ttk.Frame:
        bar = ttk.Frame(self.body)
        bar.pack(fill="x", pady=(14, 0))
        for text, cmd, style in reversed(specs):
            ttk.Button(bar, text=text, command=cmd, style=style or "TButton").pack(side="right", padx=(6, 0))
        return bar

    def show(self) -> Any:
        center(self, self.parent)
        self.deiconify()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.wait_window(self)
        return self.result

    def ok(self, result: Any = True) -> None:
        self.result = result
        self.destroy()

    def cancel(self) -> None:
        self.result = None
        self.destroy()


def confirm(parent: tk.Misc, text: str, title: str = "VPS-manager") -> bool:
    dlg = Dialog(parent, title)
    ttk.Label(dlg.body, text=text, wraplength=380, justify="left").pack(anchor="w")
    dlg.buttons((t("Yes"), lambda: dlg.ok(True), "Accent.TButton"), (t("No"), dlg.cancel, ""))
    dlg.bind("<Return>", lambda e: dlg.ok(True))
    return bool(dlg.show())


def message(parent: tk.Misc, text: str, title: str = "VPS-manager", error: bool = False) -> None:
    dlg = Dialog(parent, t("Error") if error and title == "VPS-manager" else title)
    ttk.Label(dlg.body, text=("⛔ " if error else "ℹ ") + text, wraplength=420, justify="left").pack(anchor="w")
    dlg.buttons((t("OK"), dlg.cancel, "Accent.TButton"))
    dlg.bind("<Return>", lambda e: dlg.cancel())
    dlg.show()


def ask_text(parent: tk.Misc, prompt: str, default: str = "", title: str = "VPS-manager",
             ok_text: str | None = None, validator: Callable[[str], str | None] | None = None,
             secret: bool = False) -> str | None:
    """Single-line input dialog. validator returns an error text or None."""
    dlg = Dialog(parent, title)
    ttk.Label(dlg.body, text=prompt).pack(anchor="w")
    var = tk.StringVar(value=default)
    entry = ttk.Entry(dlg.body, textvariable=var, width=42, show="•" if secret else "")
    entry.pack(fill="x", pady=(6, 0))
    err = ttk.Label(dlg.body, text="", foreground="#d33")
    err.pack(anchor="w")

    def submit() -> None:
        value = var.get() if secret else var.get().strip()
        if validator:
            problem = validator(value)
            if problem:
                err.configure(text=problem)
                return
        dlg.ok(value)

    dlg.buttons((ok_text or t("Add"), submit, "Accent.TButton"), (t("Dismiss"), dlg.cancel, ""))
    dlg.bind("<Return>", lambda e: submit())
    entry.focus_set()
    entry.select_range(0, "end")
    return dlg.show()


def show_text(parent: tk.Misc, title: str, text: str, width: int = 90, height: int = 24) -> None:
    dlg = Dialog(parent, title, resizable=True)
    box = tk.Text(dlg.body, width=width, height=height, wrap="word", font="TkFixedFont")
    sb = ttk.Scrollbar(dlg.body, command=box.yview)
    box.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    box.pack(fill="both", expand=True)
    box.insert("1.0", text)
    box.configure(state="disabled")
    dlg.buttons((t("Close"), dlg.cancel, "Accent.TButton"))
    dlg.show()


# ---------------------------------------------------------------- tables
class Table(ttk.Frame):
    """Treeview with scrollbar, filtering and right-click menu."""

    def __init__(self, parent: tk.Misc, columns: Sequence[tuple[str, str, int]], height: int = 10,
                 on_context: Callable[[tk.Event, str | None], None] | None = None,
                 on_double: Callable[[str], None] | None = None, anchor_map: dict[str, str] | None = None,
                 selectmode: str = "browse"):
        super().__init__(parent)
        self.keys = [c[0] for c in columns]
        self.tree = ttk.Treeview(self, columns=self.keys, show="headings", height=height, selectmode=selectmode)
        for key, title, width in columns:
            self.tree.heading(key, text=title, command=lambda k=key: self.sort_by(k))
            self.tree.column(key, width=width, anchor=(anchor_map or {}).get(key, "w"), stretch=True)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._rows: list[tuple[str, tuple]] = []
        self._query = ""
        self._sort: tuple[str, bool] | None = None
        self.on_context = on_context
        self.on_double = on_double
        self.tree.bind("<Button-3>", self._ctx)
        self.tree.bind("<Button-2>", self._ctx)
        self.tree.bind("<Double-1>", self._dbl)

    def set_rows(self, rows: Iterable[tuple[str, Sequence[Any]]]) -> None:
        self._rows = [(iid, tuple(vals)) for iid, vals in rows]
        self._render()

    def _render(self) -> None:
        sel = self.selected()
        self.tree.delete(*self.tree.get_children())
        rows = self._rows
        if self._query:
            q = self._query.lower()
            rows = [r for r in rows if any(q in str(v).lower() for v in r[1])]
        if self._sort:
            idx = self.keys.index(self._sort[0])
            rows = sorted(rows, key=lambda r: _sort_key(r[1][idx]), reverse=self._sort[1])
        for iid, vals in rows:
            self.tree.insert("", "end", iid=iid, values=vals)
        if sel and self.tree.exists(sel):
            self.tree.selection_set(sel)

    def filter(self, query: str) -> None:
        self._query = query.strip()
        self._render()

    def sort_by(self, key: str) -> None:
        rev = bool(self._sort and self._sort[0] == key and not self._sort[1])
        self._sort = (key, rev)
        self._render()

    def selected(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def values(self, iid: str) -> tuple:
        return tuple(self.tree.item(iid, "values"))

    def _ctx(self, ev: tk.Event) -> None:
        iid = self.tree.identify_row(ev.y)
        if iid:
            self.tree.selection_set(iid)
        if self.on_context:
            self.on_context(ev, iid or None)

    def _dbl(self, ev: tk.Event) -> None:
        iid = self.tree.identify_row(ev.y)
        if iid and self.on_double:
            self.on_double(iid)


def _sort_key(v: Any):
    s = str(v)
    try:
        return (0, float(s.split()[0].replace("%", "")), s)
    except (ValueError, IndexError):
        return (1, 0.0, s.lower())


def popup_menu(parent: tk.Misc, ev: tk.Event, items: Sequence[tuple[str, Callable[[], None] | None] | None]) -> None:
    """Shows a context menu at the event position. None entry = separator, callable None = disabled."""
    menu = tk.Menu(parent, tearoff=0)
    for item in items:
        if item is None:
            menu.add_separator()
        else:
            label, cmd = item
            menu.add_command(label=label, command=cmd or (lambda: None), state="normal" if cmd else "disabled")
    try:
        menu.tk_popup(ev.x_root, ev.y_root)
    finally:
        menu.grab_release()


class SearchBox(ttk.Frame):
    """🔎 + entry; calls on_change(text) as the user types."""

    def __init__(self, parent: tk.Misc, on_change: Callable[[str], None], width: int = 24):
        super().__init__(parent)
        ttk.Label(self, text="🔎").pack(side="left", padx=(0, 4))
        self.var = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.var, width=width)
        self.entry.pack(side="left", fill="x", expand=True)
        self.var.trace_add("write", lambda *a: on_change(self.var.get()))


class ScrollFrame(ttk.Frame):
    """Vertically scrollable frame (used for the server list rows)."""

    def __init__(self, parent: tk.Misc, theme: Theme, bg: str | None = None, inner_style: str = "TFrame"):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=bg or theme.bg, highlightthickness=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, style=inner_style)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.bind("<Enter>", lambda e: self._bind_wheel(True))
        self.canvas.bind("<Leave>", lambda e: self._bind_wheel(False))

    def _bind_wheel(self, on: bool) -> None:
        if on:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, ev: tk.Event) -> None:
        if self.inner.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-ev.delta / 120), "units")


class Graph(tk.Canvas):
    """Small line graph for 0..max values."""

    def __init__(self, parent: tk.Misc, theme: Theme, height: int = 60, color: str | None = None,
                 fixed_max: float | None = 100.0):
        super().__init__(parent, height=height, bg=theme.field_bg, highlightthickness=1,
                         highlightbackground=theme.border)
        self.theme = theme
        self.color = color or theme.accent
        self.fixed_max = fixed_max
        self.values: list[float] = []
        self.bind("<Configure>", lambda e: self.redraw())

    def set_values(self, values: Iterable[float]) -> None:
        self.values = list(values)
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10 or h < 10:
            return
        for frac in (0.25, 0.5, 0.75):
            y = h - frac * (h - 4) - 2
            self.create_line(0, y, w, y, fill=self.theme.border, dash=(2, 4))
        vals = self.values
        if len(vals) < 2:
            return
        top = self.fixed_max if self.fixed_max else max(max(vals) * 1.2, 0.1)
        n = len(vals)
        pts = []
        for i, v in enumerate(vals):
            x = i * (w - 2) / (n - 1) + 1
            y = h - 2 - min(v, top) / top * (h - 4)
            pts += [x, y]
        self.create_polygon([pts[0], h - 1] + pts + [pts[-2], h - 1], fill=_blend(self.color, self.theme.field_bg), outline="")
        self.create_line(*pts, fill=self.color, width=2)


def _blend(c1: str, c2: str) -> str:
    from .theme import mix
    return mix(c2, c1, 0.25)


class OutputWindow(tk.Toplevel):
    """Live output of a remote command."""

    def __init__(self, parent: tk.Misc, title: str):
        super().__init__(parent.winfo_toplevel())
        self.title(title)
        self.geometry("720x420")
        self.configure(bg=ttk.Style().lookup("TFrame", "background") or "#151f31")
        self.status = tk.StringVar(value=t("Working..."))
        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)
        box = ttk.Frame(body)
        box.pack(fill="both", expand=True)
        self.text = tk.Text(box, wrap="word", font="TkFixedFont", state="disabled")
        sb = ttk.Scrollbar(box, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("bad", foreground="#e5484d")
        self.text.tag_configure("ok", foreground="#2fa05a")
        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=(8, 0))
        ttk.Label(bar, textvariable=self.status, style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text=t("Close"), command=self.destroy).pack(side="right")

    def append(self, line: str, tag: str = "") -> None:
        if not alive(self):
            return
        self.text.configure(state="normal")
        self.text.insert("end", line + "\n", tag)
        self.text.see("end")
        self.text.configure(state="disabled")

    def finish(self, code: int) -> None:
        if not alive(self):
            return
        self.status.set(t("Exit code: {code}", code=code))
        self.append(t("Exit code: {code}", code=code), "ok" if code == 0 else "bad")


class Toast:
    """Fallback in-app notification."""

    def __init__(self, root: tk.Tk, theme: Theme):
        self.root = root
        self.theme = theme

    def show(self, title: str, text: str, ms: int = 6000) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        frame = tk.Frame(win, bg=self.theme.field_bg, highlightthickness=1, highlightbackground=self.theme.accent)
        frame.pack()
        tk.Label(frame, text=title, font="TkHeadingFont", bg=self.theme.field_bg, fg=self.theme.fg).pack(anchor="w", padx=12, pady=(8, 0))
        tk.Label(frame, text=text, wraplength=300, justify="left", bg=self.theme.field_bg, fg=self.theme.fg).pack(anchor="w", padx=12, pady=(0, 8))
        win.update_idletasks()
        x = self.root.winfo_screenwidth() - win.winfo_reqwidth() - 20
        y = self.root.winfo_screenheight() - win.winfo_reqheight() - 70
        win.geometry(f"+{x}+{y}")
        win.after(ms, win.destroy)
        win.bind("<Button-1>", lambda e: win.destroy())
