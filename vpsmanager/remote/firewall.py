"""Firewall manager (ufw)."""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

from ..ssh import Connection, SSHError
from .logs import SERVER_LOG

PROTOS = ("tcp", "udp", "both")


@dataclass
class Rule:
    port: str            # "443" or "8000:8100"
    proto: str           # tcp | udp | both
    source: str = "Any"  # Any | ip | ip list ("1.1.1.1, 2.2.2.2")
    note: str = ""
    active: bool = True

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.port, self.proto, self.source)


def validate_port(text: str) -> str:
    text = text.strip().replace("-", ":")
    m = re.fullmatch(r"(\d{1,5})(?::(\d{1,5}))?", text)
    if not m:
        raise ValueError("Port must be a number 1-65535 or a range 8000:8100")
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    if not (1 <= a <= 65535 and 1 <= b <= 65535 and a <= b):
        raise ValueError("Port must be in range 1-65535")
    return text


def parse_ip_list(text: str) -> list[str]:
    ips = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            ips.append(str(ipaddress.ip_network(line, strict=False)) if "/" in line else str(ipaddress.ip_address(line)))
        except ValueError:
            raise ValueError(f"Invalid IP address: {line}")
    if not ips:
        raise ValueError("IP file is empty")
    return ips


def build_rule_commands(rule: Rule, action: str = "allow") -> list[str]:
    """ufw commands for a rule. action: 'allow' or 'delete'."""
    protos = ["tcp", "udp"] if rule.proto == "both" else [rule.proto]
    sources = ["any"] if rule.source in ("Any", "", None) else [s.strip() for s in rule.source.split(",")]
    cmds = []
    for src in sources:
        for proto in protos:
            if src == "any":
                body = f"allow {rule.port}/{proto}"
            else:
                body = f"allow from {src} to any port {rule.port} proto {proto}"
            cmds.append(f"ufw {'delete ' if action == 'delete' else ''}{body}")
    return cmds


_LINE = re.compile(r"^(?P<to>\S+(?: \(v6\))?)\s+ALLOW(?: IN)?\s+(?P<frm>.+?)\s*$")


def _combine(entries: list[tuple[str, str, str]]) -> list[Rule]:
    """entries: (port, proto tcp|udp|both, source) -> merged rules (tcp+udp -> both, several IPs -> one rule)."""
    protos: dict[tuple[str, str], set[str]] = {}
    for port, proto, source in entries:
        protos.setdefault((port, source), set()).add(proto)
    rules: dict[tuple[str, str, str], Rule] = {}
    for (port, source), ps in protos.items():
        proto = "both" if ("both" in ps or {"tcp", "udp"} <= ps) else next(iter(ps))
        k = (port, proto, "Any" if source == "Any" else "custom")
        if k in rules and source != "Any":
            rules[k].source += f", {source}"
        else:
            rules[k] = Rule(port, proto, source)
    return list(rules.values())


def parse_ufw_status(text: str) -> tuple[bool, list[Rule]]:
    """Parses `ufw status` output. Returns (enabled, active rules)."""
    enabled = bool(re.search(r"^Status:\s+active", text, re.M | re.I))
    entries = []
    for raw in text.splitlines():
        if "(v6)" in raw:
            continue
        m = _LINE.match(raw.strip())
        if not m:
            continue
        to, frm = m.group("to"), m.group("frm").strip()
        if "/" in to:
            port, proto = to.split("/", 1)
        else:
            port, proto = to, "both"
        if not re.fullmatch(r"\d+(:\d+)?", port):
            continue  # application profiles (e.g. "OpenSSH") have no numeric port
        source = "Any" if frm.lower().startswith("anywhere") else frm
        entries.append((port, proto, source))
    return enabled, _combine(entries)


_ADDED_SIMPLE = re.compile(r"^ufw\s+allow\s+(?:in\s+)?(\d+(?::\d+)?)(?:/(tcp|udp))?\s*$")
_ADDED_FROM = re.compile(r"^ufw\s+allow\s+(?:in\s+)?from\s+(\S+)\s+to\s+any\s+port\s+(\d+(?::\d+)?)(?:\s+proto\s+(tcp|udp))?\s*$")


def parse_ufw_added(text: str) -> list[Rule]:
    """Parses `ufw show added` (works even when the firewall is disabled)."""
    entries = []
    for raw in text.splitlines():
        line = raw.strip()
        m = _ADDED_SIMPLE.match(line)
        if m:
            entries.append((m.group(1), m.group(2) or "both", "Any"))
            continue
        m = _ADDED_FROM.match(line)
        if m:
            src = "Any" if m.group(1).lower() in ("any", "anywhere", "0.0.0.0/0") else m.group(1)
            entries.append((m.group(2), m.group(3) or "both", src))
    return _combine(entries)


def ssh_port_of(conn: Connection) -> int:
    return conn.port


def is_ssh_rule(rule: Rule, ssh_port: int) -> bool:
    try:
        a, _, b = rule.port.partition(":")
        lo, hi = int(a), int(b or a)
        return lo <= ssh_port <= hi
    except ValueError:
        return False


class Firewall:
    def __init__(self, conn: Connection):
        self.conn = conn

    def installed(self) -> bool:
        return self.conn.run("command -v ufw", timeout=10).ok

    def install(self, on_line=None) -> None:
        cmd = ("if command -v apt-get >/dev/null; then DEBIAN_FRONTEND=noninteractive apt-get install -y ufw; "
               "elif command -v dnf >/dev/null; then dnf install -y ufw; "
               "elif command -v yum >/dev/null; then yum install -y ufw; "
               "else echo 'Unsupported package manager'; exit 1; fi")
        code = self.conn.stream(cmd, on_line or (lambda l: None), sudo=True)
        if code != 0:
            raise SSHError("ufw installation failed")

    def status(self) -> tuple[bool, list[Rule]]:
        """(enabled, rules). Rules come from `ufw show added`, so they are visible while the firewall is off."""
        res = self.conn.run("ufw status", sudo=True, timeout=20)
        if not res.ok:
            raise SSHError((res.err or res.out).strip() or "ufw status failed")
        enabled, rules = parse_ufw_status(res.out)
        added = self.conn.run("ufw show added", sudo=True, timeout=20)
        if added.ok:
            parsed = parse_ufw_added(added.out)
            if parsed or not rules:
                rules = parsed
        return enabled, rules

    def enable(self) -> None:
        # keep SSH reachable before turning the firewall on
        self._run(f"ufw allow {self.conn.port}/tcp")
        self._run("ufw --force enable")
        self.conn.log_event(SERVER_LOG, "info", "Firewall enabled")

    def disable(self) -> None:
        self._run("ufw disable")
        self.conn.log_event(SERVER_LOG, "warning", "Firewall disabled")

    def apply(self, rule: Rule) -> None:
        for c in build_rule_commands(rule, "allow"):
            self._run(c)
        self.conn.log_event(SERVER_LOG, "info", f"Firewall rule allowed: {rule.port}/{rule.proto} ({rule.source})")

    def remove(self, rule: Rule) -> None:
        if is_ssh_rule(rule, self.conn.port):
            raise SSHError(f"SSH port {self.conn.port} is protected")
        for c in build_rule_commands(rule, "delete"):
            res = self.conn.run(c, sudo=True, timeout=20)
            if not res.ok and "Could not delete non-existent rule" not in (res.out + res.err):
                raise SSHError((res.err or res.out).strip())
        self.conn.log_event(SERVER_LOG, "info", f"Firewall rule removed: {rule.port}/{rule.proto} ({rule.source})")

    def _run(self, cmd: str) -> None:
        res = self.conn.run(cmd, sudo=True, timeout=30)
        if not res.ok:
            raise SSHError((res.err or res.out).strip() or f"'{cmd}' failed")
