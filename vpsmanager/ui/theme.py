"""Theme support: 3x-ui dark style by default, customizable via font, background and text color."""
from __future__ import annotations

import re
import sys
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from tkinter import ttk

FONT_CHOICES = ["Default", "Times New Roman", "PT Astra Serif"]
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")
_HEX3 = re.compile(r"^#?([0-9a-fA-F]{3})$")

# 3x-ui signature dark palette defaults
DEFAULT_BG = "#151f31"
DEFAULT_FG = "#e8eef5"
ACCENT_3XUI = "#008771"
ACCENT_3XUI_HOVER = "#00a389"

THEME_PRESETS: dict[str, tuple[str, str]] = {
    "Dark (3x-ui)": ("#151f31", "#e8eef5"),
    "Light (3x-ui)": ("#f4f6f9", "#1f2937"),
    "Midnight": ("#121212", "#e4e4e7"),
    "Classic Light": ("#f0f0f0", "#000000"),
}


def match_preset(bg: str, fg: str) -> str | None:
    nb, nf = normalize_color(bg), normalize_color(fg)
    for name, (pbg, pfg) in THEME_PRESETS.items():
        if nb == pbg and nf == pfg:
            return name
    return None


def normalize_color(text: str) -> str | None:
    """'#RRGGBB' / 'RRGGBB' / '#RGB' -> '#rrggbb', else None."""
    text = (text or "").strip()
    m = _HEX.match(text)
    if m:
        return "#" + m.group(1).lower()
    m = _HEX3.match(text)
    if m:
        return "#" + "".join(c * 2 for c in m.group(1)).lower()
    return None


def _rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _hex(r: float, g: float, b: float) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))


def mix(c1: str, c2: str, ratio: float) -> str:
    a, b = _rgb(c1), _rgb(c2)
    return _hex(*(a[i] * (1 - ratio) + b[i] * ratio for i in range(3)))


def luminance(c: str) -> float:
    r, g, b = _rgb(c)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


@dataclass
class Theme:
    font: str = "Default"
    bg: str = DEFAULT_BG
    fg: str = DEFAULT_FG

    @classmethod
    def from_settings(cls, s: dict) -> "Theme":
        return cls(
            s.get("font", "Default"),
            normalize_color(s.get("bg_color", "")) or DEFAULT_BG,
            normalize_color(s.get("fg_color", "")) or DEFAULT_FG,
        )

    @property
    def dark(self) -> bool:
        return luminance(self.bg) < 0.5

    @property
    def card_bg(self) -> str:
        """Elevated surface for cards, tables and panels (3x-ui #1b273c on default bg)."""
        return mix(self.bg, "#3a5480", 0.17) if self.dark else mix(self.bg, "#ffffff", 0.72)

    @property
    def field_bg(self) -> str:
        """Input / editor / log canvas background."""
        return mix(self.bg, "#090e18", 0.32) if self.dark else mix(self.bg, "#ffffff", 0.85)

    @property
    def header_bg(self) -> str:
        """Table headings & top bar surface."""
        return mix(self.bg, "#3a5480", 0.24) if self.dark else mix(self.bg, self.fg, 0.08)

    @property
    def border(self) -> str:
        return mix(self.bg, "#6b85b0", 0.24) if self.dark else mix(self.bg, self.fg, 0.22)

    @property
    def button_bg(self) -> str:
        return mix(self.bg, "#466294", 0.22) if self.dark else mix(self.bg, self.fg, 0.08)

    @property
    def button_active(self) -> str:
        return mix(self.bg, "#597ab5", 0.34) if self.dark else mix(self.bg, self.fg, 0.16)

    @property
    def accent(self) -> str:
        return ACCENT_3XUI

    @property
    def accent_active(self) -> str:
        return ACCENT_3XUI_HOVER

    @property
    def accent_text(self) -> str:
        return ACCENT_3XUI_HOVER if self.dark else ACCENT_3XUI

    @property
    def select_bg(self) -> str:
        return mix(self.bg, self.accent, 0.36) if self.dark else mix(self.bg, self.accent, 0.22)

    @property
    def muted(self) -> str:
        return mix(self.bg, self.fg, 0.56)

    @property
    def side_bg(self) -> str:
        """Sidebar background (3x-ui deep navy sider)."""
        return mix(self.bg, "#080d17", 0.28) if self.dark else mix(self.bg, self.fg, 0.05)


def default_family() -> str:
    return "Segoe UI" if sys.platform == "win32" else ("SF Pro Text" if sys.platform == "darwin" else "DejaVu Sans")


def resolve_family(root: tk.Misc, choice: str) -> str:
    if choice == "Default":
        return default_family()
    available = {f.lower() for f in tkfont.families(root)}
    return choice if choice.lower() in available else default_family()


def apply_theme(root: tk.Tk, theme: Theme, size: int = 10) -> str:
    """Configures fonts, ttk styles and Tk option database in 3x-ui style. Returns font family."""
    family = resolve_family(root, theme.font)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
        try:
            tkfont.nametofont(name, root=root).configure(family=family, size=size)
        except tk.TclError:
            pass
    try:
        tkfont.nametofont("TkHeadingFont", root=root).configure(weight="bold")
    except tk.TclError:
        pass
    mono = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
    try:
        tkfont.nametofont("TkFixedFont", root=root).configure(family=mono, size=size)
    except tk.TclError:
        pass

    root.configure(bg=theme.bg)
    for pattern, value in {
        "*Background": theme.bg,
        "*Foreground": theme.fg,
        "*Text.background": theme.field_bg,
        "*Text.foreground": theme.fg,
        "*Text.insertBackground": theme.accent_active,
        "*Text.selectBackground": theme.accent,
        "*Text.selectForeground": "#ffffff",
        "*Text.relief": "flat",
        "*Text.highlightThickness": 1,
        "*Text.highlightBackground": theme.border,
        "*Text.highlightColor": theme.accent,
        "*Listbox.background": theme.field_bg,
        "*Listbox.foreground": theme.fg,
        "*Menu.background": theme.card_bg,
        "*Menu.foreground": theme.fg,
        "*Menu.activeBackground": theme.accent,
        "*Menu.activeForeground": "#ffffff",
        "*Menu.borderWidth": 1,
        "*Canvas.highlightThickness": 0,
        "*TCombobox*Listbox.background": theme.card_bg,
        "*TCombobox*Listbox.foreground": theme.fg,
        "*TCombobox*Listbox.selectBackground": theme.accent,
        "*TCombobox*Listbox.selectForeground": "#ffffff",
    }.items():
        root.option_add(pattern, value)

    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass

    st.configure(
        ".",
        background=theme.bg,
        foreground=theme.fg,
        fieldbackground=theme.field_bg,
        bordercolor=theme.border,
        lightcolor=theme.border,
        darkcolor=theme.border,
        troughcolor=theme.field_bg,
        focuscolor=theme.accent,
        font=(family, size),
    )

    # Containers & cards
    st.configure("TFrame", background=theme.bg)
    st.configure("Side.TFrame", background=theme.side_bg)
    st.configure("Top.TFrame", background=theme.card_bg)
    st.configure("Card.TFrame", background=theme.card_bg, bordercolor=theme.border, relief="solid", borderwidth=1)
    st.configure("CardInner.TFrame", background=theme.card_bg)

    # Labels
    st.configure("TLabel", background=theme.bg, foreground=theme.fg)
    st.configure("Side.TLabel", background=theme.side_bg, foreground=theme.fg)
    st.configure("SideBrand.TLabel", background=theme.side_bg, foreground=theme.accent_text,
                 font=(family, size + 3, "bold"))
    st.configure("Top.TLabel", background=theme.card_bg, foreground=theme.fg)
    st.configure("TopTitle.TLabel", background=theme.card_bg, foreground=theme.fg, font=(family, size + 3, "bold"))
    st.configure("TopMuted.TLabel", background=theme.card_bg, foreground=theme.muted)
    st.configure("Card.TLabel", background=theme.card_bg, foreground=theme.fg)
    st.configure("CardHead.TLabel", background=theme.card_bg, foreground=theme.fg, font=(family, size, "bold"))
    st.configure("CardMuted.TLabel", background=theme.card_bg, foreground=theme.muted)
    st.configure("Muted.TLabel", background=theme.bg, foreground=theme.muted)
    st.configure("Title.TLabel", background=theme.bg, foreground=theme.fg, font=(family, size + 4, "bold"))
    st.configure("Head.TLabel", background=theme.bg, foreground=theme.fg, font=(family, size, "bold"))

    # LabelFrames styled as 3x-ui cards
    st.configure("TLabelframe", background=theme.card_bg, bordercolor=theme.border, relief="solid", borderwidth=1)
    st.configure("TLabelframe.Label", background=theme.card_bg, foreground=theme.accent_text,
                 font=(family, size, "bold"))

    # Buttons
    st.configure(
        "TButton",
        background=theme.button_bg,
        foreground=theme.fg,
        bordercolor=theme.border,
        lightcolor=theme.button_bg,
        darkcolor=theme.button_bg,
        padding=(12, 5),
        relief="solid",
        borderwidth=1,
    )
    st.map(
        "TButton",
        background=[("active", theme.button_active), ("pressed", theme.button_active), ("disabled", theme.bg)],
        bordercolor=[("active", theme.accent), ("focus", theme.accent)],
        foreground=[("disabled", theme.muted)],
    )

    st.configure(
        "Accent.TButton",
        background=theme.accent,
        foreground="#ffffff",
        bordercolor=theme.accent,
        lightcolor=theme.accent,
        darkcolor=theme.accent,
        padding=(14, 5),
        relief="solid",
        borderwidth=1,
        font=(family, size, "bold"),
    )
    st.map(
        "Accent.TButton",
        background=[("active", theme.accent_active), ("pressed", mix(theme.accent, "#000000", 0.15)),
                    ("disabled", theme.button_bg)],
        bordercolor=[("active", theme.accent_active)],
        foreground=[("disabled", theme.muted)],
    )

    st.configure(
        "Icon.TButton",
        background=theme.button_bg,
        foreground=theme.fg,
        bordercolor=theme.border,
        lightcolor=theme.button_bg,
        darkcolor=theme.button_bg,
        padding=(7, 4),
        relief="solid",
        borderwidth=1,
    )
    st.map("Icon.TButton", background=[("active", theme.button_active)], bordercolor=[("active", theme.accent)])

    # Sidebar navigation items (3x-ui sider style)
    st.configure(
        "Side.TButton",
        background=theme.side_bg,
        foreground=theme.muted,
        anchor="w",
        padding=(14, 10),
        borderwidth=0,
        relief="flat",
    )
    st.map(
        "Side.TButton",
        background=[("active", theme.card_bg)],
        foreground=[("active", theme.fg)],
    )
    st.configure(
        "SideActive.TButton",
        background=theme.select_bg,
        foreground="#ffffff" if theme.dark else theme.fg,
        anchor="w",
        padding=(14, 10),
        borderwidth=0,
        relief="flat",
        font=(family, size, "bold"),
    )
    st.map(
        "SideActive.TButton",
        background=[("active", theme.select_bg)],
        foreground=[("active", "#ffffff" if theme.dark else theme.fg)],
    )

    # Inputs
    st.configure(
        "TEntry",
        fieldbackground=theme.field_bg,
        foreground=theme.fg,
        insertcolor=theme.accent_active,
        bordercolor=theme.border,
        lightcolor=theme.field_bg,
        darkcolor=theme.field_bg,
        padding=5,
    )
    st.map("TEntry", bordercolor=[("focus", theme.accent)], lightcolor=[("focus", theme.accent)])

    st.configure(
        "TSpinbox",
        fieldbackground=theme.field_bg,
        background=theme.button_bg,
        foreground=theme.fg,
        arrowcolor=theme.fg,
        bordercolor=theme.border,
        padding=4,
    )
    st.map("TSpinbox", bordercolor=[("focus", theme.accent)])

    st.configure(
        "TCombobox",
        fieldbackground=theme.field_bg,
        background=theme.button_bg,
        foreground=theme.fg,
        arrowcolor=theme.fg,
        bordercolor=theme.border,
        padding=5,
    )
    st.map(
        "TCombobox",
        fieldbackground=[("readonly", theme.field_bg)],
        foreground=[("readonly", theme.fg)],
        selectbackground=[("readonly", theme.field_bg)],
        selectforeground=[("readonly", theme.fg)],
        bordercolor=[("focus", theme.accent)],
    )

    # Checkbuttons / Radiobuttons
    st.configure("TCheckbutton", background=theme.bg, foreground=theme.fg, indicatorbackground=theme.field_bg,
                 indicatorforeground=theme.accent_active)
    st.configure("TRadiobutton", background=theme.bg, foreground=theme.fg, indicatorbackground=theme.field_bg,
                 indicatorforeground=theme.accent_active)
    st.map(
        "TCheckbutton",
        background=[("active", theme.bg)],
        indicatorbackground=[("selected", theme.accent), ("active", theme.button_bg)],
        indicatorforeground=[("selected", "#ffffff")],
    )
    st.map(
        "TRadiobutton",
        background=[("active", theme.bg)],
        indicatorbackground=[("selected", theme.accent), ("active", theme.button_bg)],
        indicatorforeground=[("selected", "#ffffff")],
    )

    # Notebook tabs
    st.configure("TNotebook", background=theme.bg, bordercolor=theme.border, tabmargins=(2, 4, 2, 0))
    st.configure(
        "TNotebook.Tab",
        background=theme.card_bg,
        foreground=theme.muted,
        bordercolor=theme.border,
        padding=(16, 7),
    )
    st.map(
        "TNotebook.Tab",
        background=[("selected", theme.accent), ("active", theme.button_active)],
        foreground=[("selected", "#ffffff"), ("active", theme.fg)],
        expand=[("selected", (0, 0, 0, 2))],
    )

    # Tables (Ant Design / 3x-ui dark table style)
    st.configure(
        "Treeview",
        background=theme.card_bg,
        fieldbackground=theme.card_bg,
        foreground=theme.fg,
        rowheight=int(size * 3.0),
        bordercolor=theme.border,
        relief="solid",
        borderwidth=1,
    )
    st.map(
        "Treeview",
        background=[("selected", theme.select_bg)],
        foreground=[("selected", "#ffffff" if theme.dark else theme.fg)],
    )
    st.configure(
        "Treeview.Heading",
        background=theme.header_bg,
        foreground=theme.fg,
        bordercolor=theme.border,
        lightcolor=theme.header_bg,
        darkcolor=theme.header_bg,
        relief="flat",
        padding=(8, 7),
        font=(family, size, "bold"),
    )
    st.map("Treeview.Heading", background=[("active", theme.button_active)])

    # Scrollbars & progressbar
    st.configure(
        "Vertical.TScrollbar",
        background=theme.button_bg,
        arrowcolor=theme.muted,
        bordercolor=theme.bg,
        troughcolor=theme.field_bg,
        relief="flat",
    )
    st.configure(
        "Horizontal.TScrollbar",
        background=theme.button_bg,
        arrowcolor=theme.muted,
        bordercolor=theme.bg,
        troughcolor=theme.field_bg,
        relief="flat",
    )
    st.map("Vertical.TScrollbar", background=[("active", theme.accent)])
    st.map("Horizontal.TScrollbar", background=[("active", theme.accent)])

    st.configure(
        "Horizontal.TProgressbar",
        background=theme.accent,
        troughcolor=theme.field_bg,
        bordercolor=theme.border,
        lightcolor=theme.accent,
        darkcolor=theme.accent,
        thickness=8,
    )
    st.configure("TPanedwindow", background=theme.bg)
    st.configure("TSeparator", background=theme.border)
    return family
