"""Service / process management (systemd + Docker)."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

from ..ssh import Connection, SSHError
from .logs import SERVER_LOG

SYSTEM_CMD = (
    "systemctl show '*.service' --state=loaded,active,inactive,failed -p Id,MainPID,ActiveState,SubState,UnitFileState "
    "--no-pager 2>/dev/null; echo '@@PS'; ps -eo pid=,pcpu=,pmem= 2>/dev/null"
)
DOCKER_CMD = (
    "command -v docker >/dev/null 2>&1 || exit 0; "
    "docker ps -a --format '{{.Names}}|{{.State}}|{{.ID}}' 2>/dev/null; echo '@@STATS'; "
    "docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemPerc}}' 2>/dev/null; echo '@@RESTART'; "
    "docker ps -a -q 2>/dev/null | xargs -r docker inspect --format '{{.Name}}|{{.HostConfig.RestartPolicy.Name}}' 2>/dev/null"
)


@dataclass
class Item:
    name: str
    kind: str          # system | docker
    status: str        # Active | Inactive | Failed | ...
    cpu: float = 0.0
    ram: float = 0.0
    autostart: bool = False

    @property
    def running(self) -> bool:
        return self.status.lower() in ("active", "running")


def parse_systemd(text: str) -> list[Item]:
    main, _, ps_text = text.partition("@@PS")
    usage: dict[str, tuple[float, float]] = {}
    for line in ps_text.splitlines():
        cols = line.split()
        if len(cols) == 3 and cols[0].isdigit():
            try:
                usage[cols[0]] = (float(cols[1]), float(cols[2]))
            except ValueError:
                pass
    items = []
    for block in re.split(r"\n\s*\n", main.strip()):
        props = dict(l.split("=", 1) for l in block.splitlines() if "=" in l)
        name = props.get("Id", "")
        if not name.endswith(".service") or "@." in name:
            continue
        pid = props.get("MainPID", "0")
        cpu, ram = usage.get(pid, (0.0, 0.0)) if pid != "0" else (0.0, 0.0)
        state = props.get("ActiveState", "inactive")
        items.append(Item(
            name[:-8], "system", state.capitalize(), cpu, ram,
            props.get("UnitFileState", "") in ("enabled", "enabled-runtime", "static", "alias"),
        ))
    items.sort(key=lambda i: i.name.lower())
    return items


def _pct(v: str) -> float:
    try:
        return float(v.strip().rstrip("%"))
    except ValueError:
        return 0.0


def parse_docker(text: str) -> list[Item]:
    main, _, rest = text.partition("@@STATS")
    stats_text, _, restart_text = rest.partition("@@RESTART")
    stats = {}
    for line in stats_text.splitlines():
        p = line.split("|")
        if len(p) == 3:
            stats[p[0]] = (_pct(p[1]), _pct(p[2]))
    restart = {}
    for line in restart_text.splitlines():
        p = line.split("|")
        if len(p) == 2:
            restart[p[0].lstrip("/")] = p[1] not in ("", "no")
    items = []
    for line in main.splitlines():
        p = line.split("|")
        if len(p) >= 2 and p[0]:
            cpu, ram = stats.get(p[0], (0.0, 0.0))
            items.append(Item(p[0], "docker", "Active" if p[1] == "running" else p[1].capitalize(),
                              cpu, ram, restart.get(p[0], False)))
    items.sort(key=lambda i: i.name.lower())
    return items


def load(conn: Connection, kind: str) -> list[Item]:
    """kind: system | docker | all"""
    items: list[Item] = []
    if kind in ("system", "all"):
        res = conn.run(SYSTEM_CMD, timeout=40)
        items += parse_systemd(res.out)
    if kind in ("docker", "all"):
        res = conn.run(DOCKER_CMD, timeout=40)
        items += parse_docker(res.out)
    return items


def _check(res, what: str) -> None:
    if not res.ok:
        raise SSHError((res.err or res.out).strip() or f"{what} failed")


def _target(item: Item) -> str:
    return shlex.quote(item.name + ".service") if item.kind == "system" else shlex.quote(item.name)


def start_stop(conn: Connection, item: Item) -> None:
    action = "stop" if item.running else "start"
    if item.kind == "system":
        cmd = f"systemctl {action} {_target(item)}"
    else:
        cmd = f"docker {action} {_target(item)}"
    _check(conn.run(cmd, sudo=item.kind == "system", timeout=90), "Start/Stop")
    conn.log_event(SERVER_LOG, "info", f"Service {action}: {item.name} ({item.kind})")


def restart(conn: Connection, item: Item) -> None:
    cmd = f"systemctl restart {_target(item)}" if item.kind == "system" else f"docker restart {_target(item)}"
    _check(conn.run(cmd, sudo=item.kind == "system", timeout=90), "Restart")
    conn.log_event(SERVER_LOG, "info", f"Service restarted: {item.name} ({item.kind})")


def set_autostart(conn: Connection, item: Item, on: bool) -> None:
    if item.kind == "system":
        cmd = f"systemctl {'enable' if on else 'disable'} {_target(item)}"
    else:
        cmd = f"docker update --restart={'unless-stopped' if on else 'no'} {_target(item)}"
    _check(conn.run(cmd, sudo=item.kind == "system", timeout=60), "Auto start")
    conn.log_event(SERVER_LOG, "info", f"Service autostart {'on' if on else 'off'}: {item.name} ({item.kind})")
