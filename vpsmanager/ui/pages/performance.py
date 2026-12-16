"""Performance page: CPU / RAM / Storage / Network with live graphs."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...i18n import t
from ...remote.perf import human_bytes
from ..widgets import Graph, alive
from .base import Page


class Card(ttk.LabelFrame):
    def __init__(self, parent, title: str, theme, fixed_max=100.0, color=None, two_graphs=False):
        super().__init__(parent, text=" " + title + " ", padding=10)
        self.lines: list[tk.StringVar] = []
        self.sub = tk.StringVar()
        ttk.Label(self, textvariable=self.sub, style="CardMuted.TLabel").pack(anchor="w")
        self.big = tk.StringVar()
        ttk.Label(self, textvariable=self.big, style="CardHead.TLabel").pack(anchor="w", pady=(2, 0))
        self.stats = tk.StringVar()
        ttk.Label(self, textvariable=self.stats, style="Card.TLabel").pack(anchor="w")
        self.graph = Graph(self, theme, height=70, fixed_max=fixed_max, color=color)
        self.graph.pack(fill="both", expand=True, pady=(8, 0))
        self.graph2: Graph | None = None
        if two_graphs:
            self.graph2 = Graph(self, theme, height=70, fixed_max=None, color="#faad14")
            self.graph2.pack(fill="both", expand=True, pady=(6, 0))


class PerformancePage(Page):
    def __init__(self, parent, app, session):
        super().__init__(parent, app, session)
        self.running = False
        self.columnconfigure((0, 1), weight=1, uniform="c")
        self.rowconfigure((0, 1), weight=1, uniform="r")
        th = self.theme
        self.cpu = Card(self, t("CPU"), th, color="#00a389")
        self.ram = Card(self, t("RAM"), th, color="#1890ff")
        self.disk = Card(self, t("Storage"), th, color="#9254de")
        self.net = Card(self, t("Network"), th, fixed_max=None, color="#00a389", two_graphs=True)
        self.cpu.grid(row=0, column=0, sticky="nsew", padx=(0, 5), pady=(0, 5))
        self.ram.grid(row=0, column=1, sticky="nsew", padx=(5, 0), pady=(0, 5))
        self.disk.grid(row=1, column=0, sticky="nsew", padx=(0, 5), pady=(5, 0))
        self.net.grid(row=1, column=1, sticky="nsew", padx=(5, 0), pady=(5, 0))

    def on_show(self) -> None:
        self.running = True
        self._tick()

    def on_hide(self) -> None:
        self.running = False

    def _tick(self) -> None:
        if not self.running or not alive(self):
            return
        try:
            self.update_values()
        except Exception:
            pass
        self.after(1000, self._tick)

    @staticmethod
    def _stats(m) -> str:
        return f"{t('Avg')}: {m.avg:.1f}%    {t('Max')}: {m.peak:.1f}%"

    def update_values(self) -> None:
        s = self.session.sampler
        info = s.static
        with s.lock:
            cpu_vals, ram_vals, disk_vals = list(s.cpu.values), list(s.ram.values), list(s.disk.values)
            in_vals, out_vals = list(s.net_in.values), list(s.net_out.values)
            disks = list(s.disks)
            net_total = s.net_total

        # CPU
        sub = info.get("cpu_name", "")
        cores, thr, ghz = info.get("cores", ""), info.get("threads", ""), info.get("mhz", "")
        if cores or thr:
            sub += f"   {cores}/{thr}" + (f"  {ghz} GHz" if ghz else "")
        self.cpu.sub.set(sub)
        self.cpu.big.set(f"{t('Usage %')}: {s.cpu.last:.1f}%")
        self.cpu.stats.set(self._stats(s.cpu))
        self.cpu.graph.set_values(cpu_vals)

        # RAM
        self.ram.sub.set(f"{human_bytes(s.ram_used)} / {human_bytes(s.ram_total)}")
        self.ram.big.set(f"{t('Usage %')}: {s.ram.last:.1f}%")
        self.ram.stats.set(self._stats(s.ram))
        self.ram.graph.set_values(ram_vals)

        # Storage
        if disks:
            d = max(disks, key=lambda x: x.size)
            self.disk.sub.set(f"{d.name}   {t('Free')}: {human_bytes(d.free)} / {human_bytes(d.size)}")
            self.disk.big.set(f"{t('Usage %')}: {d.usage:.1f}%")
        self.disk.stats.set(self._stats(s.disk))
        self.disk.graph.set_values(disk_vals)

        # Network
        ping = "-" if s.ping_ms is None else str(s.ping_ms)
        self.net.sub.set(t("Ping: {ms} ms", ms=ping) + f"   {t('Total in/out')}: {human_bytes(net_total[0])} / {human_bytes(net_total[1])}")
        self.net.big.set(f"{t('In: Mbps')} {s.net_in.last:.2f}    {t('Out: Mbps')} {s.net_out.last:.2f}")
        self.net.stats.set(f"{t('Max')}: ↓{s.net_in.peak:.2f}  ↑{s.net_out.peak:.2f} Mbps")
        self.net.graph.set_values(in_vals)
        if self.net.graph2:
            self.net.graph2.set_values(out_vals)
