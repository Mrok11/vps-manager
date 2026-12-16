"""Quick Events Console: one-click installation of ready-made services."""
from __future__ import annotations

import re
import secrets
import shlex
import threading
from dataclasses import dataclass
from typing import Callable

from ..ssh import Connection, SSHError

SERVER_LOG = "/var/log/server.log"

PKG_DETECT = r"""
set -e
export DEBIAN_FRONTEND=noninteractive
if command -v apt-get >/dev/null 2>&1; then PM=apt
elif command -v dnf >/dev/null 2>&1; then PM=dnf
elif command -v yum >/dev/null 2>&1; then PM=yum
else echo "Unsupported package manager (apt/dnf/yum required)"; exit 1; fi
pm_install() {
  if [ "$PM" = apt ]; then apt-get update -y && apt-get install -y "$@"; else $PM install -y "$@"; fi
}
open_port() {  # open_port PORT PROTO
  if command -v ufw >/dev/null 2>&1 && ufw status | grep -qi "Status: active"; then ufw allow "$1/$2" || true; fi
  if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd --permanent --add-port="$1/$2" && firewall-cmd --reload || true; fi
}
"""


@dataclass
class Preset:
    key: str
    default_port: int


PRESETS = {
    "vpn": Preset("vpn", 20000),
    "web": Preset("web", 80),
    "files": Preset("files", 8080),
}


def validate_port(text: str, default: int) -> int:
    text = (text or "").strip()
    if not text:
        return default
    if not text.isdigit() or not (1 <= int(text) <= 65535):
        raise ValueError("Port must be a number 1-65535")
    return int(text)


def nginx_script(port: int) -> str:
    return PKG_DETECT + f"""
PORT={int(port)}
echo "[1/4] Installing nginx"
pm_install nginx
echo "[2/4] Creating site"
mkdir -p /var/www/vps-manager
cat > /var/www/vps-manager/index.html <<'HTML'
<!doctype html><meta charset="utf-8"><title>VPS-manager</title>
<h1>It works!</h1><p>This site was created by VPS-manager.</p>
HTML
if [ -d /etc/nginx/sites-enabled ]; then
  [ "$PORT" = 80 ] && rm -f /etc/nginx/sites-enabled/default
  CONF=/etc/nginx/conf.d/vps-manager.conf
else
  CONF=/etc/nginx/conf.d/vps-manager.conf
fi
mkdir -p /etc/nginx/conf.d
cat > "$CONF" <<NGINX
server {{
    listen $PORT;
    listen [::]:$PORT;
    server_name _;
    root /var/www/vps-manager;
    index index.html;
    location / {{ try_files \\$uri \\$uri/ =404; }}
}}
NGINX
echo "[3/4] Checking config"
nginx -t
echo "[4/4] Starting nginx"
systemctl enable nginx
systemctl restart nginx
open_port $PORT tcp
echo "Website: http://$(hostname -I | awk '{{print $1}}'):$PORT"
"""


def filebrowser_script(port: int, password: str) -> str:
    return PKG_DETECT + f"""
PORT={int(port)}
ADMIN_PASS={shlex.quote(password)}
echo "[1/4] Installing FileBrowser"
command -v curl >/dev/null 2>&1 || pm_install curl
curl -fsSL https://raw.githubusercontent.com/filebrowser/get/master/get.sh | bash
echo "[2/4] Configuring"
mkdir -p /srv/filebrowser /etc/filebrowser
DB=/etc/filebrowser/filebrowser.db
rm -f "$DB"
filebrowser config init -d "$DB" -a 0.0.0.0 -p $PORT -r /srv/filebrowser
filebrowser users add admin "$ADMIN_PASS" --perm.admin -d "$DB"
echo "[3/4] Creating systemd service"
cat > /etc/systemd/system/filebrowser.service <<UNIT
[Unit]
Description=File Browser
After=network.target

[Service]
ExecStart=$(command -v filebrowser) -d $DB
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable filebrowser
systemctl restart filebrowser
echo "[4/4] Opening firewall"
open_port $PORT tcp
echo "FileBrowser: http://$(hostname -I | awk '{{print $1}}'):$PORT"
echo "Login: admin"
echo "Password: $ADMIN_PASS"
"""


def wireguard_script(port: int, endpoint: str) -> str:
    return PKG_DETECT + f"""
PORT={int(port)}
ENDPOINT={shlex.quote(endpoint)}
echo "[1/5] Installing WireGuard"
pm_install wireguard wireguard-tools || pm_install wireguard-tools
echo "[2/5] Generating keys"
umask 077
mkdir -p /etc/wireguard/clients
cd /etc/wireguard
[ -f server.key ] || wg genkey | tee server.key | wg pubkey > server.pub
wg genkey | tee clients/client1.key | wg pubkey > clients/client1.pub
SRV_PRIV=$(cat server.key); SRV_PUB=$(cat server.pub)
CL_PRIV=$(cat clients/client1.key); CL_PUB=$(cat clients/client1.pub)
IFACE=$(ip route show default | awk '/default/ {{print $5; exit}}')
echo "[3/5] Writing wg0.conf"
cat > wg0.conf <<WG
[Interface]
Address = 10.8.0.1/24
ListenPort = $PORT
PrivateKey = $SRV_PRIV
PostUp = iptables -A FORWARD -i wg0 -j ACCEPT; iptables -A FORWARD -o wg0 -j ACCEPT; iptables -t nat -A POSTROUTING -o $IFACE -j MASQUERADE
PostDown = iptables -D FORWARD -i wg0 -j ACCEPT; iptables -D FORWARD -o wg0 -j ACCEPT; iptables -t nat -D POSTROUTING -o $IFACE -j MASQUERADE

[Peer]
PublicKey = $CL_PUB
AllowedIPs = 10.8.0.2/32
WG
cat > clients/client1.conf <<CLIENT
[Interface]
PrivateKey = $CL_PRIV
Address = 10.8.0.2/24
DNS = 1.1.1.1

[Peer]
PublicKey = $SRV_PUB
Endpoint = $ENDPOINT:$PORT
AllowedIPs = 0.0.0.0/0, ::/0
PersistentKeepalive = 25
CLIENT
echo "[4/5] Enabling IP forwarding"
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-vps-manager-wg.conf
sysctl -p /etc/sysctl.d/99-vps-manager-wg.conf
echo "[5/5] Starting WireGuard"
systemctl enable wg-quick@wg0
systemctl restart wg-quick@wg0
open_port $PORT udp
echo "{CLIENT_BEGIN}"
cat /etc/wireguard/clients/client1.conf
echo "{CLIENT_END}"
"""


CLIENT_BEGIN = "----BEGIN CLIENT CONFIG----"
CLIENT_END = "----END CLIENT CONFIG----"


def extract_client_config(lines: list[str]) -> str | None:
    if CLIENT_BEGIN not in lines or CLIENT_END not in lines:
        return None
    a, b = lines.index(CLIENT_BEGIN), lines.index(CLIENT_END)
    return "\n".join(lines[a + 1:b]) + "\n"


def make_password(n: int = 16) -> str:
    alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def build_script(kind: str, port: int, endpoint: str, password: str = "") -> str:
    if kind == "web":
        return nginx_script(port)
    if kind == "files":
        return filebrowser_script(port, password or make_password())
    if kind == "vpn":
        return wireguard_script(port, endpoint)
    raise ValueError(kind)


TITLES = {"web": "Nginx", "files": "FileBrowser", "vpn": "WireGuard"}


def install(conn: Connection, kind: str, port: int, on_line: Callable[[str], None],
            stop: threading.Event | None = None) -> tuple[bool, list[str]]:
    """Runs the installer. Returns (ok, collected lines). Logs the result on the server."""
    lines: list[str] = []

    def collect(line: str) -> None:
        lines.append(line)
        on_line(line)

    script = build_script(kind, port, conn.host)
    code = conn.run_script(script, collect, sudo=True, stop=stop)
    ok = code == 0
    title = TITLES[kind]
    if ok:
        conn.log_event(SERVER_LOG, "info", f"{title} installed on port {port}")
        on_line("System: Done!")
    else:
        conn.log_event(SERVER_LOG, "error", f"{title} installation failed (exit code {code})")
        on_line(f"System: Failed (exit code {code})")
    return ok, lines
