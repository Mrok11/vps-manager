"""SSH key helpers: generation, import, fingerprint."""
from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path

import paramiko


def default_key_dir(storage_keys_dir: Path) -> str:
    ssh = Path.home() / ".ssh" / "vps-manager"
    return str(ssh)


def load_private_key(path: str, passphrase: str | None = None) -> paramiko.PKey:
    last: Exception | None = None
    for cls in (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey):
        try:
            return cls.from_private_key_file(path, password=passphrase)
        except paramiko.PasswordRequiredException:
            raise
        except Exception as e:
            last = e
    raise ValueError(f"Not a supported private key: {last}")


def fingerprint(key: paramiko.PKey) -> str:
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def public_line(key: paramiko.PKey, comment: str = "vps-manager") -> str:
    return f"{key.get_name()} {key.get_base64()} {comment}"


def generate_key(name: str, directory: str, bits: int = 3072) -> tuple[str, str, str]:
    """Creates <directory>/<name> (+ .pub). Returns (private_path, fingerprint, public_line)."""
    safe = "".join(c for c in name if c.isalnum() or c in "-_.") or "id_rsa"
    folder = Path(directory).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / safe
    if path.exists():
        raise FileExistsError(str(path))
    key = paramiko.RSAKey.generate(bits)
    key.write_private_key_file(str(path))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    pub = public_line(key, safe)
    Path(str(path) + ".pub").write_text(pub + "\n", encoding="utf-8")
    return str(path), fingerprint(key), pub


def import_key(path: str, passphrase: str | None = None) -> tuple[str, str]:
    """Validates a private key file. Returns (name, fingerprint)."""
    try:
        key = load_private_key(path, passphrase)
        fp = fingerprint(key)
    except paramiko.PasswordRequiredException:
        fp = "(encrypted)"
    return Path(path).name, fp
