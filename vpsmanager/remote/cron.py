"""Visual cron scheduler: tasks stored in the user's crontab, tagged with a marker comment."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

from ..ssh import Connection, SSHError
from .logs import SCRIPT_LOG, SERVER_LOG

MARK = "# vpsm:"
OFF = "#off# "
REMOTE_DIR = ".vps-manager/scripts"
LOG_FILE = "/var/log/script.log"


@dataclass
class Task:
    name: str
    time: str       # HH:MM
    command: str    # remote script path
    active: bool = True

    @property
    def status(self) -> str:
        return "Active" if self.active else "Inactive"


def validate_time(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("Time must be in HH:MM format (00:00 - 23:59)")
    return int(m.group(1)), int(m.group(2))


def validate_name(name: str) -> str:
    name = (name or "").strip()
    if not name or "\n" in name or "#" in name:
        raise ValueError("Invalid task name")
    return name


def render_line(task: Task, log: str = LOG_FILE) -> str:
    h, m = validate_time(task.time)
    line = f"{m} {h} * * * {task.command} >> {log} 2>&1 {MARK}{task.name}"
    return line if task.active else OFF + line


_TASK_RE = re.compile(r"^(?P<m>\d{1,2}) (?P<h>\d{1,2}) \* \* \* (?P<cmd>.+?)(?: >>.*?2>&1)? " + re.escape(MARK) + r"(?P<name>.+)$")


def parse_line(line: str) -> Task | None:
    active = True
    body = line.strip()
    if body.startswith(OFF):
        active, body = False, body[len(OFF):]
    m = _TASK_RE.match(body)
    if not m:
        return None
    return Task(m.group("name").strip(), f"{int(m.group('h')):02d}:{int(m.group('m')):02d}", m.group("cmd").strip(), active)


def parse_crontab(text: str) -> list[Task]:
    return [t for t in (parse_line(l) for l in text.splitlines()) if t]


def rebuild_crontab(text: str, tasks: list[Task], log: str = LOG_FILE) -> str:
    """Keeps foreign lines intact and replaces all vps-manager tasks."""
    foreign = [l for l in text.splitlines() if parse_line(l) is None]
    lines = foreign + [render_line(t, log) for t in tasks]
    return "\n".join(lines).strip("\n") + "\n"


class Cron:
    def __init__(self, conn: Connection):
        self.conn = conn

    def _read(self) -> str:
        res = self.conn.run("crontab -l 2>/dev/null", timeout=15)
        return res.out if res.ok else ""

    def _write(self, text: str) -> None:
        res = self.conn.run("crontab -", stdin=text, timeout=15)
        if not res.ok:
            raise SSHError((res.err or res.out).strip() or "crontab update failed")

    def list(self) -> list[Task]:
        return parse_crontab(self._read())

    def save(self, tasks: list[Task]) -> None:
        names = [t.name for t in tasks]
        if len(set(names)) != len(names):
            raise SSHError("Task names must be unique")
        if self.conn.user == "root":
            log = LOG_FILE
        else:  # a regular user cannot write to /var/log
            log = "$HOME/.vps-manager/script.log"
            self.conn.run("mkdir -p $HOME/.vps-manager", timeout=15)
        self._write(rebuild_crontab(self._read(), tasks, log))
        self.conn.log_event(SERVER_LOG, "info", f"Cron tasks updated ({len(tasks)} tasks)")

    def upload_script(self, name: str, text: str) -> str:
        """Uploads a library script to the server and returns its absolute remote path."""
        with self.conn.sftp_lock:
            sftp = self.conn.sftp()
            home = sftp.normalize(".")
        folder = f"{home}/{REMOTE_DIR}"
        res = self.conn.run(f"mkdir -p {shlex.quote(folder)}", timeout=15)
        if not res.ok:
            raise SSHError(res.err.strip())
        remote = f"{folder}/{name}"
        with self.conn.sftp_lock:
            with self.conn.sftp().open(remote, "wb") as f:
                f.write(text.replace("\r\n", "\n").encode("utf-8"))
        self.conn.run(f"chmod +x {shlex.quote(remote)}", timeout=15)
        return remote

    def run_now(self, task: Task, on_line) -> int:
        code = self.conn.stream(f"bash {shlex.quote(task.command)}", on_line)
        self.conn.log_event(SCRIPT_LOG, "info" if code == 0 else "error",
                            f"Cron task {task.name} finished with exit code {code}")
        return code
