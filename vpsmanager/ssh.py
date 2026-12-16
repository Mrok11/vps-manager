"""SSH / SFTP layer built on paramiko."""
from __future__ import annotations

import os
import posixpath
import shlex
import socket
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Callable

try:
    import paramiko
except ImportError:  # pragma: no cover - reported to the user by the UI
    paramiko = None  # type: ignore


class SSHError(Exception):
    pass


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


# ---------------------------------------------------------------------------
# Availability check (server list status: 🟢 24 ms / 🔴 Offline / 🟡 Timeout)
# ---------------------------------------------------------------------------
def ping_host(host: str, port: int = 22, timeout: float = 2.0) -> tuple[str, int | None]:
    """TCP ping to the SSH port. Returns ("online", ms) | ("timeout", None) | ("offline", None)."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            pass
    except socket.timeout:
        return "timeout", None
    except OSError as e:
        # no route / refused / DNS failure
        if getattr(e, "errno", None) in (110, 10060):  # ETIMEDOUT / WSAETIMEDOUT
            return "timeout", None
        return "offline", None
    return "online", max(1, int((time.perf_counter() - start) * 1000))


def format_ping(status: str, ms: int | None) -> str:
    if status == "online":
        return f"🟢 {ms} ms"
    if status == "timeout":
        return "🟡 Timeout"
    return "🔴 Offline"


# ---------------------------------------------------------------------------
class Connection:
    """One live SSH session to a server profile."""

    def __init__(self, server: dict, known_hosts: str | None = None, key_lookup: Callable[[str], dict | None] | None = None):
        if paramiko is None:
            raise SSHError("paramiko is not installed (pip install paramiko)")
        self.server = server
        self.known_hosts = known_hosts
        self.key_lookup = key_lookup
        self.client: "paramiko.SSHClient | None" = None
        self._sftp: "paramiko.SFTPClient | None" = None
        self._sftp_lock = threading.RLock()
        self.sftp_lock = self._sftp_lock

    # ---- connect / disconnect ----------------------------------------
    @property
    def user(self) -> str:
        return self.server.get("user") or "root"

    @property
    def host(self) -> str:
        return self.server["host"]

    @property
    def port(self) -> int:
        return int(self.server.get("port") or 22)

    def _load_pkey(self):
        key = self.key_lookup(self.server.get("key_id", "")) if self.key_lookup else None
        if not key:
            raise SSHError("SSH-key is not selected or was removed from the SSH-key manager")
        path = key["path"]
        if not os.path.isfile(path):
            raise SSHError(f"SSH-key file not found: {path}")
        passphrase = self.server.get("password") or None
        last: Exception | None = None
        for cls in (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey):
            try:
                return cls.from_private_key_file(path, password=passphrase)
            except paramiko.PasswordRequiredException:
                raise SSHError("The SSH-key is encrypted: enter its passphrase in the password field")
            except Exception as e:  # wrong key type -> try next
                last = e
        raise SSHError(f"Cannot read SSH-key: {last}")

    def connect(self, timeout: float = 10.0) -> None:
        client = paramiko.SSHClient()
        if self.known_hosts:
            try:
                if os.path.exists(self.known_hosts):
                    client.load_host_keys(self.known_hosts)
            except Exception:
                pass
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(
            hostname=self.host, port=self.port, username=self.user,
            timeout=timeout, banner_timeout=timeout, auth_timeout=timeout,
            allow_agent=False, look_for_keys=False,
        )
        if self.server.get("auth") == "key":
            kwargs["pkey"] = self._load_pkey()
        else:
            kwargs["password"] = self.server.get("password", "")
        try:
            client.connect(**kwargs)
        except paramiko.AuthenticationException:
            client.close()
            raise SSHError("Authentication failed")
        except (socket.timeout, TimeoutError):
            client.close()
            raise SSHError("Connection timed out")
        except (paramiko.SSHException, OSError) as e:
            client.close()
            raise SSHError(str(e) or e.__class__.__name__)
        transport = client.get_transport()
        if transport:
            transport.set_keepalive(15)
        self.client = client
        if self.known_hosts:
            try:
                client.save_host_keys(self.known_hosts)
            except Exception:
                pass

    def close(self) -> None:
        with self._sftp_lock:
            if self._sftp is not None:
                try:
                    self._sftp.close()
                except Exception:
                    pass
                self._sftp = None
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None

    @property
    def alive(self) -> bool:
        if self.client is None:
            return False
        t = self.client.get_transport()
        return bool(t and t.is_active())

    # ---- command execution -------------------------------------------
    def _wrap(self, cmd: str, sudo: bool) -> tuple[str, str]:
        """Returns (command, stdin_prefix)."""
        if not sudo or self.user == "root":
            return cmd, ""
        if self.server.get("auth") == "key":
            return f"sudo -n sh -c {shlex.quote(cmd)}", ""
        return f"sudo -S -p '' sh -c {shlex.quote(cmd)}", self.server.get("password", "") + "\n"

    def run(self, cmd: str, timeout: float = 30.0, sudo: bool = False, stdin: str = "") -> Result:
        if not self.alive:
            raise SSHError("Not connected")
        full, prefix = self._wrap(cmd, sudo)
        try:
            chan = self.client.get_transport().open_session(timeout=timeout)
            chan.settimeout(timeout)
            chan.exec_command(full)
            data = prefix + stdin
            if data:
                chan.sendall(data.encode("utf-8"))
            chan.shutdown_write()
            out, err = bytearray(), bytearray()
            deadline = time.monotonic() + timeout
            while True:
                got = False
                while chan.recv_ready():
                    out += chan.recv(65536)
                    got = True
                while chan.recv_stderr_ready():
                    err += chan.recv_stderr(65536)
                    got = True
                if chan.exit_status_ready() and not chan.recv_ready() and not chan.recv_stderr_ready():
                    break
                if time.monotonic() > deadline:
                    chan.close()
                    raise SSHError("Command timed out")
                if not got:
                    time.sleep(0.03)
            code = chan.recv_exit_status()
            chan.close()
        except SSHError:
            raise
        except Exception as e:
            raise SSHError(str(e) or e.__class__.__name__)
        return Result(code, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))

    def stream(self, cmd: str, on_line: Callable[[str], None], sudo: bool = False,
               stdin: str = "", stop: threading.Event | None = None) -> int:
        """Runs a command and delivers merged stdout/stderr line by line. Returns exit code."""
        if not self.alive:
            raise SSHError("Not connected")
        full, prefix = self._wrap(cmd, sudo)
        try:
            chan = self.client.get_transport().open_session()
            chan.set_combine_stderr(True)
            chan.exec_command(full)
            data = prefix + stdin
            if data:
                chan.sendall(data.encode("utf-8"))
            chan.shutdown_write()
            buf = b""
            while True:
                if stop is not None and stop.is_set():
                    chan.close()
                    return -1
                if chan.recv_ready():
                    buf += chan.recv(4096)
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        on_line(line.decode("utf-8", "replace").rstrip("\r"))
                elif chan.exit_status_ready():
                    while chan.recv_ready():
                        buf += chan.recv(4096)
                    break
                else:
                    time.sleep(0.05)
            if buf:
                for line in buf.decode("utf-8", "replace").splitlines():
                    on_line(line)
            code = chan.recv_exit_status()
            chan.close()
            return code
        except SSHError:
            raise
        except Exception as e:
            raise SSHError(str(e) or e.__class__.__name__)

    def run_script(self, text: str, on_line: Callable[[str], None], sudo: bool = False,
                   stop: threading.Event | None = None) -> int:
        """Uploads a script to /tmp and executes it with bash, streaming its output."""
        remote = f"/tmp/vpsm-{uuid.uuid4().hex[:10]}.sh"
        with self.sftp_lock:
            sftp = self.sftp()
            with sftp.open(remote, "wb") as f:
                f.write(text.replace("\r\n", "\n").encode("utf-8"))
        try:
            return self.stream(f"bash {remote}", on_line, sudo=sudo, stop=stop)
        finally:
            try:
                self.run(f"rm -f {remote}", timeout=10)
            except SSHError:
                pass

    # ---- sftp ----------------------------------------------------------
    def sftp(self) -> "paramiko.SFTPClient":
        with self._sftp_lock:
            if self._sftp is None:
                if not self.alive:
                    raise SSHError("Not connected")
                try:
                    self._sftp = self.client.open_sftp()
                except Exception as e:
                    raise SSHError(f"SFTP is not available: {e}")
            return self._sftp

    # ---- misc ----------------------------------------------------------
    def log_event(self, file: str, level: str, message: str) -> None:
        """Appends a line to a server log (best effort)."""
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{level.upper()}] {message}"
        parent = posixpath.dirname(file) or "/var/log"
        cmd = f"mkdir -p {shlex.quote(parent)} && cat >> {shlex.quote(file)}"
        try:
            res = self.run(cmd, sudo=True, stdin=line + "\n", timeout=15)
            if not res.ok and self.user != "root":
                self.run(cmd, sudo=False, stdin=line + "\n", timeout=15)
        except SSHError:
            pass


def test_connection(server: dict, known_hosts: str | None = None, key_lookup=None) -> tuple[bool, str]:
    """Used by the 'Test' button before saving a server profile."""
    conn = Connection(server, known_hosts, key_lookup)
    try:
        conn.connect(timeout=8)
        res = conn.run("echo ok", timeout=8)
        return (res.ok and "ok" in res.out), (res.err.strip() or "OK")
    except SSHError as e:
        return False, str(e)
    finally:
        conn.close()
