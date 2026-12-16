"""Local persistent storage (JSON files in the application data folder)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from . import secrets_store


def app_dir() -> Path:
    override = os.environ.get("VPS_MANAGER_HOME")
    if override:
        p = Path(override)
    elif sys.platform == "win32":
        p = Path(os.environ.get("APPDATA", str(Path.home()))) / "VPS-manager"
    else:
        p = Path.home() / ".vps-manager"
    p.mkdir(parents=True, exist_ok=True)
    return p


DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "en",
    "autostart": False,
    "notifications": True,
    "font": "Default",
    "bg_color": "#151f31",
    "fg_color": "#e8eef5",
    "cpu_alert": 90,
    "ram_alert": 90,
}

DEFAULT_SERVER_PORT = 22


class JsonFile:
    """Thread-safe JSON file with atomic writes."""

    def __init__(self, path: Path, default: Any):
        self.path = path
        self.default = default
        self._lock = threading.RLock()

    def load(self) -> Any:
        with self._lock:
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return json.loads(json.dumps(self.default))

    def save(self, data: Any) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass


class Storage:
    """All application data: settings, servers, ssh keys, scripts, backups."""

    def __init__(self, root: Path | None = None):
        self.root = root or app_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.scripts_dir = self.root / "scripts"
        self.backups_dir = self.root / "backups"
        self.keys_dir = self.root / "keys"
        for d in (self.scripts_dir, self.backups_dir, self.keys_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._settings = JsonFile(self.root / "settings.json", DEFAULT_SETTINGS)
        self._servers = JsonFile(self.root / "servers.json", [])
        self._keys = JsonFile(self.root / "ssh_keys.json", [])
        self._fw = JsonFile(self.root / "firewall_rules.json", {})
        self.known_hosts = self.root / "known_hosts"

    # ---- settings ----------------------------------------------------
    def get_settings(self) -> dict[str, Any]:
        data = dict(DEFAULT_SETTINGS)
        data.update(self._settings.load())
        return data

    def save_settings(self, settings: dict[str, Any]) -> None:
        self._settings.save(settings)

    def reset_settings(self) -> dict[str, Any]:
        self._settings.save(dict(DEFAULT_SETTINGS))
        return dict(DEFAULT_SETTINGS)

    def reset_theme(self) -> dict[str, Any]:
        s = self.get_settings()
        for k in ("font", "bg_color", "fg_color"):
            s[k] = DEFAULT_SETTINGS[k]
        self.save_settings(s)
        return s

    # ---- servers -----------------------------------------------------
    def list_servers(self) -> list[dict[str, Any]]:
        servers = self._servers.load()
        for s in servers:
            s["password"] = secrets_store.unprotect(s.get("password", ""))
        return servers

    def _write_servers(self, servers: list[dict[str, Any]]) -> None:
        out = []
        for s in servers:
            c = dict(s)
            c["password"] = secrets_store.protect(c.get("password", ""))
            out.append(c)
        self._servers.save(out)

    def next_default_server_name(self) -> str:
        return f"server №{len(self.list_servers()) + 1}"

    def add_server(self, server: dict[str, Any]) -> dict[str, Any]:
        servers = self.list_servers()
        server = dict(server)
        server["id"] = uuid.uuid4().hex
        servers.append(server)
        self._write_servers(servers)
        return server

    def update_server(self, server: dict[str, Any]) -> None:
        servers = self.list_servers()
        for i, s in enumerate(servers):
            if s["id"] == server["id"]:
                servers[i] = dict(server)
                break
        self._write_servers(servers)

    def delete_server(self, server_id: str) -> None:
        servers = [s for s in self.list_servers() if s["id"] != server_id]
        self._write_servers(servers)
        rules = self._fw.load()
        if server_id in rules:
            del rules[server_id]
            self._fw.save(rules)

    # ---- firewall rule notes / disabled rules (per server) ------------
    def get_fw_rules(self, server_id: str) -> list[dict[str, Any]]:
        return self._fw.load().get(server_id, [])

    def save_fw_rules(self, server_id: str, rules: list[dict[str, Any]]) -> None:
        data = self._fw.load()
        data[server_id] = rules
        self._fw.save(data)

    # ---- ssh keys ----------------------------------------------------
    def list_keys(self) -> list[dict[str, Any]]:
        return self._keys.load()

    def add_key(self, name: str, path: str, fingerprint: str = "") -> dict[str, Any]:
        keys = self.list_keys()
        entry = {
            "id": uuid.uuid4().hex,
            "name": name,
            "path": path,
            "fingerprint": fingerprint,
            "added": time.strftime("%d.%m.%Y"),
        }
        keys.append(entry)
        self._keys.save(keys)
        return entry

    def delete_key(self, key_id: str) -> None:
        self._keys.save([k for k in self.list_keys() if k["id"] != key_id])

    def get_key(self, key_id: str) -> dict[str, Any] | None:
        for k in self.list_keys():
            if k["id"] == key_id:
                return k
        return None

    # ---- scripts library ---------------------------------------------
    def list_scripts(self) -> list[dict[str, Any]]:
        out = []
        for p in sorted(self.scripts_dir.iterdir()):
            if p.is_file():
                st = p.stat()
                out.append({
                    "name": p.name,
                    "path": str(p),
                    "modified": time.strftime("%m/%d/%Y", time.localtime(st.st_mtime)),
                    "type": "bash" if p.suffix in (".sh", "") else p.suffix.lstrip("."),
                    "size": st.st_size,
                })
        return out

    @staticmethod
    def _safe_name(name: str) -> str:
        name = os.path.basename(name.strip().replace("\\", "/"))
        if not name or name in (".", ".."):
            raise ValueError("Invalid name")
        return name

    def script_path(self, name: str) -> Path:
        return self.scripts_dir / self._safe_name(name)

    def read_script(self, name: str) -> str:
        return self.script_path(name).read_text(encoding="utf-8", errors="replace")

    def write_script(self, name: str, text: str) -> None:
        # bash scripts must use LF
        self.script_path(name).write_bytes(text.replace("\r\n", "\n").encode("utf-8"))

    def new_script_name(self, name: str) -> str:
        name = self._safe_name(name)
        if "." not in name:
            name += ".sh"
        return name

    def script_exists(self, name: str) -> bool:
        return self.script_path(name).exists()

    def rename_script(self, old: str, new: str) -> None:
        dst = self.script_path(new)
        if dst.exists():
            raise FileExistsError(new)
        self.script_path(old).rename(dst)

    def delete_script(self, name: str) -> None:
        self.script_path(name).unlink()

    def import_script(self, src: str) -> str:
        name = self._safe_name(src)
        dst = self.scripts_dir / name
        text = Path(src).read_bytes().replace(b"\r\n", b"\n")
        dst.write_bytes(text)
        return name

    # ---- backups -----------------------------------------------------
    BACKUP_FILES = ("settings.json", "servers.json", "ssh_keys.json", "firewall_rules.json", "known_hosts")

    def list_backups(self) -> list[dict[str, Any]]:
        out = []
        for p in sorted(self.backups_dir.glob("*.zip")):
            st = p.stat()
            out.append({
                "name": p.stem,
                "path": str(p),
                "created": time.strftime("%d.%m.%Y", time.localtime(st.st_mtime)),
                "size": st.st_size,
            })
        return out

    def create_backup(self, name: str) -> Path:
        name = self._safe_name(name)
        if name.lower().endswith(".zip"):
            name = name[:-4]
        dst = self.backups_dir / f"{name}.zip"
        if dst.exists():
            raise FileExistsError(name)
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for fn in self.BACKUP_FILES:
                p = self.root / fn
                if p.exists():
                    z.write(p, fn)
            for p in self.scripts_dir.iterdir():
                if p.is_file():
                    z.write(p, f"scripts/{p.name}")
        return dst

    def import_backup(self, src: str) -> Path:
        if not zipfile.is_zipfile(src):
            raise ValueError("Not a backup archive")
        name = Path(src).stem
        dst = self.backups_dir / f"{name}.zip"
        i = 1
        while dst.exists():
            i += 1
            dst = self.backups_dir / f"{name}({i}).zip"
        shutil.copyfile(src, dst)
        return dst

    def restore_backup(self, name: str) -> None:
        path = self.backups_dir / f"{self._safe_name(name)}.zip"
        with zipfile.ZipFile(path) as z:
            for member in z.namelist():
                if member in self.BACKUP_FILES:
                    (self.root / member).write_bytes(z.read(member))
                elif member.startswith("scripts/") and not member.endswith("/"):
                    fn = self._safe_name(member)
                    (self.scripts_dir / fn).write_bytes(z.read(member))

    def delete_backup(self, name: str) -> None:
        (self.backups_dir / f"{self._safe_name(name)}.zip").unlink()
