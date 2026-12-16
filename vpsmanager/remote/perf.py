"""Server performance: CPU, RAM, Storage, Network."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from ..ssh import Connection, SSHError, ping_host

HISTORY = 120

SAMPLE_CMD = (
    "cat /proc/stat | head -1; echo '@@MEM'; cat /proc/meminfo; echo '@@NET'; cat /proc/net/dev; "
    "echo '@@DF'; df -P -B1 -x tmpfs -x devtmpfs -x squashfs -x overlay -x efivarfs 2>/dev/null"
)
STATIC_CMD = (
    "grep -m1 'model name' /proc/cpuinfo; echo '@@LSCPU'; lscpu 2>/dev/null; echo '@@MEM'; "
    "grep -E 'MemTotal|SwapTotal' /proc/meminfo; echo '@@NAME'; "
    "(grep -m1 PRETTY_NAME /etc/os-release || true); hostname; uname -r"
)


# ---------------------------------------------------------------- parsers
def parse_cpu_times(line: str) -> tuple[int, int]:
    """Returns (idle, total) jiffies from the first line of /proc/stat."""
    parts = [int(x) for x in line.split()[1:] if x.isdigit()]
    if len(parts) < 4:
        raise ValueError("bad /proc/stat line")
    idle = parts[3] + (parts[4] if len(parts) > 4 else 0)  # idle + iowait
    return idle, sum(parts[:8])


def cpu_usage(prev: tuple[int, int], cur: tuple[int, int]) -> float:
    d_total = cur[1] - prev[1]
    d_idle = cur[0] - prev[0]
    if d_total <= 0:
        return 0.0
    return max(0.0, min(100.0, (d_total - d_idle) * 100.0 / d_total))


def parse_meminfo(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            num = v.strip().split()[0] if v.strip() else "0"
            if num.isdigit():
                out[k.strip()] = int(num) * 1024  # kB -> bytes
    return out


def ram_used(mem: dict[str, int]) -> tuple[int, int]:
    total = mem.get("MemTotal", 0)
    avail = mem.get("MemAvailable", mem.get("MemFree", 0))
    return max(0, total - avail), total


def parse_net_dev(text: str) -> tuple[int, int]:
    """Total (rx_bytes, tx_bytes) of all non-loopback interfaces."""
    rx = tx = 0
    for line in text.splitlines():
        if ":" not in line:
            continue
        name, data = line.split(":", 1)
        name = name.strip()
        if name == "lo" or name.startswith(("docker", "veth", "br-")):
            continue
        cols = data.split()
        if len(cols) >= 9 and cols[0].isdigit():
            rx += int(cols[0])
            tx += int(cols[8])
    return rx, tx


@dataclass
class Disk:
    device: str
    size: int
    used: int
    free: int
    mount: str

    @property
    def name(self) -> str:
        return self.device.rsplit("/", 1)[-1]

    @property
    def usage(self) -> float:
        return (self.used * 100.0 / self.size) if self.size else 0.0


def parse_df(text: str) -> list[Disk]:
    disks = []
    for line in text.splitlines()[1:]:
        cols = line.split()
        if len(cols) < 6 or not cols[1].isdigit():
            continue
        if not cols[0].startswith("/"):
            continue
        disks.append(Disk(cols[0], int(cols[1]), int(cols[2]), int(cols[3]), " ".join(cols[5:])))
    return disks


def split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {"@@MAIN": []}
    cur = "@@MAIN"
    for line in text.splitlines():
        if line.startswith("@@"):
            cur = line.strip()
            sections[cur] = []
        else:
            sections[cur].append(line)
    return {k: "\n".join(v) for k, v in sections.items()}


def parse_static(text: str) -> dict[str, str]:
    s = split_sections(text)
    info = {"cpu_name": "", "cores": "", "threads": "", "mhz": "", "ram_total": 0, "os": "", "hostname": "", "kernel": ""}
    main = s.get("@@MAIN", "")
    if ":" in main:
        info["cpu_name"] = main.split(":", 1)[1].strip()
    ls = {}
    for line in s.get("@@LSCPU", "").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            ls[k.strip()] = v.strip()
    sockets = int(ls.get("Socket(s)", "1") or 1) if ls.get("Socket(s)", "1").isdigit() else 1
    cps = ls.get("Core(s) per socket", "")
    info["cores"] = str(int(cps) * sockets) if cps.isdigit() else ""
    info["threads"] = ls.get("CPU(s)", "")
    mhz = ls.get("CPU max MHz") or ls.get("CPU MHz") or ""
    try:
        info["mhz"] = f"{float(mhz) / 1000:.2f}"
    except ValueError:
        info["mhz"] = ""
    if not info["cpu_name"]:
        info["cpu_name"] = ls.get("Model name", "CPU")
    info["ram_total"] = parse_meminfo(s.get("@@MEM", "")).get("MemTotal", 0)
    names = s.get("@@NAME", "").splitlines()
    for line in names:
        if line.startswith("PRETTY_NAME="):
            info["os"] = line.split("=", 1)[1].strip().strip('"')
    rest = [l for l in names if not l.startswith("PRETTY_NAME=") and l.strip()]
    if rest:
        info["hostname"] = rest[0].strip()
    if len(rest) > 1:
        info["kernel"] = rest[1].strip()
    return info


def human_bytes(n: float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ---------------------------------------------------------------- sampler
@dataclass
class Metric:
    values: deque = field(default_factory=lambda: deque(maxlen=HISTORY))
    total: float = 0.0
    count: int = 0
    peak: float = 0.0

    def add(self, v: float) -> None:
        self.values.append(v)
        self.total += v
        self.count += 1
        self.peak = max(self.peak, v)

    @property
    def avg(self) -> float:
        return self.total / self.count if self.count else 0.0

    @property
    def last(self) -> float:
        return self.values[-1] if self.values else 0.0


class Sampler:
    """Background sampler. Also drives threshold notifications and disconnect detection."""

    def __init__(self, conn: Connection, interval: float = 2.0,
                 on_alert: Callable[[str, str], None] | None = None,
                 on_disconnect: Callable[[], None] | None = None,
                 cpu_limit: int = 90, ram_limit: int = 90):
        self.conn = conn
        self.interval = interval
        self.on_alert = on_alert
        self.on_disconnect = on_disconnect
        self.cpu_limit = cpu_limit
        self.ram_limit = ram_limit
        self.cpu = Metric()
        self.ram = Metric()
        self.disk = Metric()
        self.net_in = Metric()
        self.net_out = Metric()
        self.ping_ms: int | None = None
        self.net_total = (0, 0)
        self.ram_used = 0
        self.ram_total = 0
        self.disks: list[Disk] = []
        self.static: dict = {}
        self._prev_cpu: tuple[int, int] | None = None
        self._prev_net: tuple[int, int, float] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hot = {"cpu": 0, "ram": 0}
        self._last_alert: dict[str, float] = {}
        self.error: str | None = None
        self.lock = threading.Lock()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="vpsm-sampler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _alert(self, key: str, title: str, msg: str) -> None:
        now = time.monotonic()
        if self.on_alert and now - self._last_alert.get(key, -1e9) > 300:
            self._last_alert[key] = now
            self.on_alert(title, msg)

    def _loop(self) -> None:
        try:
            res = self.conn.run(STATIC_CMD, timeout=15)
            self.static = parse_static(res.out)
        except SSHError:
            pass
        fails = 0
        while not self._stop.is_set():
            t0 = time.monotonic()
            if not self.conn.alive:
                self._disconnected()
                return
            try:
                self.sample()
                fails = 0
            except SSHError as e:
                fails += 1
                self.error = str(e)
                if fails >= 3 or not self.conn.alive:
                    self._disconnected()
                    return
            except Exception as e:  # parsing problems must not kill the loop
                self.error = str(e)
            self._stop.wait(max(0.2, self.interval - (time.monotonic() - t0)))

    def _disconnected(self) -> None:
        if not self._stop.is_set() and self.on_disconnect:
            self.on_disconnect()
        self._stop.set()

    def sample(self) -> None:
        res = self.conn.run(SAMPLE_CMD, timeout=15)
        if not res.out.strip():
            raise SSHError(res.err.strip() or "empty sample")
        sec = split_sections(res.out)
        now = time.monotonic()
        with self.lock:
            cur = parse_cpu_times(sec["@@MAIN"].splitlines()[0])
            if self._prev_cpu is not None:
                self.cpu.add(cpu_usage(self._prev_cpu, cur))
            self._prev_cpu = cur

            used, total = ram_used(parse_meminfo(sec.get("@@MEM", "")))
            self.ram_used, self.ram_total = used, total
            self.ram.add(used * 100.0 / total if total else 0.0)

            rx, tx = parse_net_dev(sec.get("@@NET", ""))
            self.net_total = (rx, tx)
            if self._prev_net is not None:
                dt = max(0.001, now - self._prev_net[2])
                self.net_in.add(max(0, rx - self._prev_net[0]) * 8 / dt / 1e6)
                self.net_out.add(max(0, tx - self._prev_net[1]) * 8 / dt / 1e6)
            self._prev_net = (rx, tx, now)

            self.disks = parse_df(sec.get("@@DF", ""))
            if self.disks:
                biggest = max(self.disks, key=lambda d: d.size)
                self.disk.add(biggest.usage)

        status, ms = ping_host(self.conn.host, self.conn.port, 2.0)
        self.ping_ms = ms if status == "online" else None
        self._check_limits()

    def _check_limits(self) -> None:
        for key, metric, limit, label in (("cpu", self.cpu, self.cpu_limit, "CPU"), ("ram", self.ram, self.ram_limit, "RAM")):
            if metric.last >= limit:
                self._hot[key] += 1
            else:
                self._hot[key] = 0
            if self._hot[key] >= 3:
                self._alert(key, f"{self.conn.server.get('name', '')}: {label}",
                            f"{label} load is {metric.last:.0f}% (limit {limit}%)")
