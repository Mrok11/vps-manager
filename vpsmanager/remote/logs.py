"""System logs: live server journal (journalctl / syslog) and log files under /var/log."""
from __future__ import annotations

import re
import shlex

from ..ssh import Connection, SSHError

SYSTEM_JOURNAL = "System (journalctl / syslog)"
SERVER_LOG = "/var/log/server.log"
SCRIPT_LOG = "/var/log/script.log"
DEFAULT_LOGS = [SYSTEM_JOURNAL, SERVER_LOG, SCRIPT_LOG]
LEVELS = ("Info", "Warning", "Error")

_ERR = re.compile(
    r"\b(error|err|fatal|crit(ical)?|alert|emerg|fail(ed|ure)?|denied|panic|refused|segfault|oom-killer|traceback)\b",
    re.I,
)
_WARN = re.compile(r"\b(warn(ing)?|deprecated|timeout|timed out|retry(ing)?|invalid user)\b", re.I)


def classify(line: str) -> str:
    """Level of a log line: Error / Warning / Info (default)."""
    if _ERR.search(line):
        return "Error"
    if _WARN.search(line):
        return "Warning"
    return "Info"


def filter_lines(lines: list[str], levels: set[str], query: str = "") -> list[tuple[str, str]]:
    q = query.lower()
    out = []
    for line in lines:
        lvl = classify(line)
        if lvl in levels and (not q or q in line.lower()):
            out.append((lvl, line))
    return out


def _system_read_cmd(lines: int) -> str:
    n = max(1, int(lines))
    return (
        f"if command -v journalctl >/dev/null 2>&1; then "
        f"journalctl -n {n} --no-pager -o short-iso 2>/dev/null || journalctl -n {n} --no-pager; "
        f"elif [ -r /var/log/syslog ]; then tail -n {n} /var/log/syslog; "
        f"elif [ -r /var/log/messages ]; then tail -n {n} /var/log/messages; "
        f"else dmesg -T 2>/dev/null | tail -n {n} || dmesg | tail -n {n}; fi"
    )


def _system_clear_cmd() -> str:
    return (
        "if command -v journalctl >/dev/null 2>&1; then "
        "journalctl --rotate && journalctl --vacuum-time=1s; "
        "elif [ -w /var/log/syslog ]; then : > /var/log/syslog; "
        "elif [ -w /var/log/messages ]; then : > /var/log/messages; "
        "else echo 'No writable system log found' >&2; exit 1; fi"
    )


def _run_with_fallback(conn: Connection, cmd: str, timeout: float = 30):
    res = conn.run(cmd, sudo=True, timeout=timeout)
    if not res.ok and conn.user != "root":
        res2 = conn.run(cmd, sudo=False, timeout=timeout)
        if res2.ok or "No such file" in (res2.err or res2.out):
            return res2
    return res


def discover_logs(conn: Connection) -> list[str]:
    cmd = (
        "for f in /var/log/syslog /var/log/messages /var/log/auth.log /var/log/secure "
        "/var/log/kern.log /var/log/cron.log /var/log/daemon.log /var/log/dpkg.log; do "
        "[ -f \"$f\" ] && echo \"$f\"; done; "
        "ls -1 /var/log/*.log /var/log/*/*.log 2>/dev/null | head -60"
    )
    res = _run_with_fallback(conn, cmd, timeout=15)
    found = [l.strip() for l in res.out.splitlines() if l.strip()]
    out = [SYSTEM_JOURNAL]
    for f in found:
        if f not in out:
            out.append(f)
    for f in (SERVER_LOG, SCRIPT_LOG):
        if f not in out:
            out.append(f)
    return out


def read_log(conn: Connection, path: str, lines: int = 1000) -> list[str]:
    if path == SYSTEM_JOURNAL:
        res = _run_with_fallback(conn, _system_read_cmd(lines), timeout=30)
        if not res.ok and not res.out.strip():
            raise SSHError((res.err or res.out).strip() or "Cannot read system journal")
        return res.out.splitlines()
    cmd = f"tail -n {int(lines)} {shlex.quote(path)}"
    res = _run_with_fallback(conn, cmd, timeout=30)
    if not res.ok:
        msg = (res.err or res.out).strip()
        if "No such file" in msg:
            return []
        raise SSHError(msg or "Cannot read log")
    return res.out.splitlines()


def clear_log(conn: Connection, path: str) -> None:
    cmd = _system_clear_cmd() if path == SYSTEM_JOURNAL else f": > {shlex.quote(path)}"
    res = _run_with_fallback(conn, cmd, timeout=20)
    if not res.ok:
        raise SSHError((res.err or res.out).strip() or "Cannot clear log")


def download_log(conn: Connection, path: str, local: str) -> None:
    cmd = _system_read_cmd(5000) if path == SYSTEM_JOURNAL else f"cat {shlex.quote(path)}"
    res = _run_with_fallback(conn, cmd, timeout=120)
    if not res.ok and not res.out:
        raise SSHError((res.err or res.out).strip() or "Cannot read log")
    with open(local, "w", encoding="utf-8", newline="\n") as f:
        f.write(res.out)
