"""File manager over SFTP + text file helpers for the editor."""
from __future__ import annotations

import base64
import posixpath
import shlex
import stat
import time
from dataclasses import dataclass

from ..ssh import Connection, SSHError
from .logs import SERVER_LOG

# Folders that can never be deleted or renamed from the app.
PROTECTED = {
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib32", "/lib64", "/libx32", "/lost+found",
    "/media", "/mnt", "/opt", "/proc", "/root", "/run", "/sbin", "/srv", "/sys", "/tmp", "/usr", "/var",
    "/usr/bin", "/usr/lib", "/usr/sbin", "/usr/local", "/var/lib", "/var/log", "/etc/ssh", "/etc/systemd",
}

MAX_EDIT_SIZE = 5 * 1024 * 1024


def norm(path: str) -> str:
    return posixpath.normpath("/" + path.strip().replace("\\", "/").lstrip("/"))


def is_protected(path: str) -> bool:
    return norm(path) in PROTECTED


def parent(path: str) -> str:
    return posixpath.dirname(norm(path)) or "/"


@dataclass
class Entry:
    name: str
    is_dir: bool
    size: int
    mtime: float
    mode: int

    @property
    def type_label(self) -> str:
        if self.is_dir:
            return "File folder"
        ext = posixpath.splitext(self.name)[1].lstrip(".")
        return "File" if not ext else f"{ext.upper()} File"

    @property
    def modified(self) -> str:
        return time.strftime("%d/%m/%Y %H:%M", time.localtime(self.mtime)) if self.mtime else ""


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or unit == "TB":
            return f"{n:.2f} {unit}"
    return f"{n} B"


def list_dir(conn: Connection, path: str) -> list[Entry]:
    try:
        with conn.sftp_lock:
            attrs = conn.sftp().listdir_attr(path)
    except (IOError, OSError) as e:
        raise SSHError(f"{path}: {e}")
    out = []
    for a in attrs:
        is_dir = stat.S_ISDIR(a.st_mode or 0)
        if stat.S_ISLNK(a.st_mode or 0):
            try:
                with conn.sftp_lock:
                    is_dir = stat.S_ISDIR(conn.sftp().stat(posixpath.join(path, a.filename)).st_mode)
            except (IOError, OSError):
                pass
        out.append(Entry(a.filename, is_dir, a.st_size or 0, a.st_mtime or 0, a.st_mode or 0))
    out.sort(key=lambda e: (not e.is_dir, e.name.lower()))
    return out


def home_dir(conn: Connection) -> str:
    try:
        with conn.sftp_lock:
            return conn.sftp().normalize(".")
    except (IOError, OSError):
        return "/"


def mkdir(conn: Connection, path: str) -> None:
    try:
        with conn.sftp_lock:
            conn.sftp().mkdir(path)
    except (IOError, OSError) as e:
        raise SSHError(str(e))
    conn.log_event(SERVER_LOG, "info", f"Folder created: {path}")


def create_file(conn: Connection, path: str, data: bytes = b"") -> None:
    try:
        with conn.sftp_lock:
            with conn.sftp().open(path, "wb") as f:
                f.write(data)
    except (IOError, OSError) as e:
        raise SSHError(str(e))
    conn.log_event(SERVER_LOG, "info", f"File created: {path}")


def exists(conn: Connection, path: str) -> bool:
    try:
        with conn.sftp_lock:
            conn.sftp().stat(path)
        return True
    except (IOError, OSError):
        return False


def rename(conn: Connection, old: str, new: str) -> None:
    if is_protected(old):
        raise SSHError(f"Protected system path: {old}")
    try:
        with conn.sftp_lock:
            conn.sftp().rename(old, new)
    except (IOError, OSError) as e:
        raise SSHError(str(e))
    conn.log_event(SERVER_LOG, "info", f"Renamed: {old} -> {new}")


def delete(conn: Connection, path: str, is_dir: bool) -> None:
    if is_protected(path):
        raise SSHError(f"Protected system path: {path}")
    if is_dir:
        res = conn.run(f"rm -rf -- {shlex.quote(path)}", sudo=False, timeout=120)
        if not res.ok:
            res = conn.run(f"rm -rf -- {shlex.quote(path)}", sudo=True, timeout=120)
        if not res.ok:
            raise SSHError(res.err.strip() or "Delete failed")
        conn.log_event(SERVER_LOG, "info", f"Folder deleted: {path}")
    else:
        try:
            with conn.sftp_lock:
                conn.sftp().remove(path)
        except (IOError, OSError) as e:
            raise SSHError(str(e))
        conn.log_event(SERVER_LOG, "info", f"File deleted: {path}")


def upload(conn: Connection, local: str, remote: str, progress=None) -> None:
    try:
        with conn.sftp_lock:
            conn.sftp().put(local, remote, callback=progress)
    except (IOError, OSError) as e:
        raise SSHError(str(e))
    conn.log_event(SERVER_LOG, "info", f"File uploaded: {remote}")


def download(conn: Connection, remote: str, local: str, progress=None) -> None:
    try:
        with conn.sftp_lock:
            conn.sftp().get(remote, local, callback=progress)
    except (IOError, OSError) as e:
        raise SSHError(str(e))
    conn.log_event(SERVER_LOG, "info", f"File downloaded: {remote}")


# -------------------------------------------------------------- editor
@dataclass
class TextDoc:
    text: str
    encoding: str = "utf-8"
    eol: str = "LF"


def decode_text(raw: bytes) -> TextDoc:
    eol = "CRLF" if b"\r\n" in raw else "LF"
    for enc in ("utf-8", "cp1251"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        enc, text = "utf-8", raw.decode("utf-8", "replace")
    text = text.replace("\r\n", "\n")
    return TextDoc(text, "utf-8" if enc == "utf-8" else enc, eol)


def encode_text(text: str, encoding: str = "utf-8", eol: str = "LF") -> bytes:
    text = text.replace("\r\n", "\n")
    if eol == "CRLF":
        text = text.replace("\n", "\r\n")
    return text.encode(encoding, "replace")


def read_text_file(conn: Connection, path: str) -> TextDoc:
    try:
        with conn.sftp_lock:
            size = conn.sftp().stat(path).st_size or 0
            if size > MAX_EDIT_SIZE:
                raise SSHError(f"File is too large for the editor ({format_size(size)})")
            with conn.sftp().open(path, "rb") as f:
                raw = f.read()
    except (IOError, OSError) as e:
        raise SSHError(str(e))
    if b"\x00" in raw[:4096]:
        raise SSHError("Binary file cannot be edited")
    return decode_text(raw)


def write_text_file(conn: Connection, path: str, doc: TextDoc) -> None:
    data = encode_text(doc.text, doc.encoding, doc.eol)
    try:
        with conn.sftp_lock:
            with conn.sftp().open(path, "wb") as f:
                f.write(data)
    except (IOError, OSError) as e:
        # permission denied -> retry through sudo base64 decode to preserve exact bytes/encoding
        payload = base64.b64encode(data).decode("ascii")
        res = conn.run(f"base64 -d > {shlex.quote(path)}", sudo=True, stdin=payload)
        if not res.ok:
            raise SSHError(str(e))
    conn.log_event(SERVER_LOG, "info", f"File saved: {path}")
