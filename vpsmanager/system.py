"""Start with the OS (application auto start) and OS notifications."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from . import APP_NAME

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    main = Path(sys.argv[0]).resolve()
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "python.exe":
        pyw = exe.with_name("pythonw.exe")
        if pyw.exists():
            exe = pyw
    if getattr(sys, "frozen", False):
        return f'"{exe}"'
    return f'"{exe}" "{main}"'


def _desktop_file() -> Path:
    return Path.home() / ".config" / "autostart" / "vps-manager.desktop"


def is_autostart_enabled() -> bool:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
                winreg.QueryValueEx(k, APP_NAME)
            return True
        except OSError:
            return False
    return _desktop_file().exists()


def set_autostart(enabled: bool) -> None:
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except FileNotFoundError:
                    pass
        return
    f = _desktop_file()
    if enabled:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(
            "[Desktop Entry]\nType=Application\nName=VPS-manager\n"
            f"Exec={_launch_command()}\nX-GNOME-Autostart-enabled=true\n", encoding="utf-8")
    elif f.exists():
        f.unlink()


def os_notify(title: str, message: str) -> bool:
    """Shows a system notification. Returns False if no OS mechanism is available (caller shows an in-app toast)."""
    plyer_ok = False
    try:
        import plyer  # noqa: F401
        plyer_ok = True
    except Exception:
        pass
    if not plyer_ok:
        if sys.platform == "darwin":
            pass
        elif sys.platform.startswith("linux") and shutil.which("notify-send"):
            pass
        else:
            return False

    def work() -> None:
        if plyer_ok:
            try:
                from plyer import notification
                notification.notify(title=title, message=message[:250], app_name=APP_NAME, timeout=8)
                return
            except Exception:
                pass
        try:
            if sys.platform == "darwin":
                subprocess.run(["osascript", "-e", f'display notification "{message}" with title "{title}"'], timeout=5)
            elif sys.platform.startswith("linux"):
                subprocess.run(["notify-send", title, message], timeout=5)
        except Exception:
            pass

    threading.Thread(target=work, daemon=True).start()
    return True
