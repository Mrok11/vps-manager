"""Tests for SSH keys, TCP ping, command wrapping and alert limits."""
import socket
import types

import pytest

from vpsmanager import keys
from vpsmanager.remote.perf import Sampler
from vpsmanager.ssh import Connection, format_ping, ping_host


def test_generate_and_import_key(tmp_path):
    priv, fp, pub = keys.generate_key("mykey", str(tmp_path), bits=2048)
    assert fp.startswith("SHA256:")
    assert pub.startswith("ssh-rsa ")
    assert (tmp_path / "mykey").exists()
    assert (tmp_path / "mykey.pub").exists()

    name, fp2 = keys.import_key(priv)
    assert name == "mykey" and fp2 == fp

    with pytest.raises(FileExistsError):
        keys.generate_key("mykey", str(tmp_path), bits=2048)


def test_import_invalid_key(tmp_path):
    bad = tmp_path / "not_a_key"
    bad.write_text("hello world", encoding="utf-8")
    with pytest.raises(ValueError):
        keys.import_key(str(bad))


def test_format_ping():
    assert format_ping("online", 24) == "🟢 24 ms"
    assert format_ping("offline", None) == "🔴 Offline"
    assert format_ping("timeout", None) == "🟡 Timeout"


def test_ping_local_socket():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        status, ms = ping_host("127.0.0.1", port, timeout=1.0)
        assert status == "online" and isinstance(ms, int) and ms >= 1
    finally:
        srv.close()

    status2, ms2 = ping_host("127.0.0.1", port, timeout=0.5)
    assert status2 in ("offline", "timeout") and ms2 is None


def test_connection_sudo_wrap():
    root_conn = Connection({"host": "1.1.1.1", "user": "root", "auth": "password", "password": "pw"})
    assert root_conn._wrap("ufw status", sudo=True) == ("ufw status", "")

    pw_conn = Connection({"host": "1.1.1.1", "user": "admin", "auth": "password", "password": "secret"})
    cmd, prefix = pw_conn._wrap("ufw status", sudo=True)
    assert cmd.startswith("sudo -S -p '' sh -c ") and prefix == "secret\n"

    key_conn = Connection({"host": "1.1.1.1", "user": "admin", "auth": "key", "password": ""})
    cmd2, prefix2 = key_conn._wrap("ufw status", sudo=True)
    assert cmd2.startswith("sudo -n sh -c ") and prefix2 == ""


def test_sampler_alert_triggers_after_three_hot_samples():
    alerts = []
    dummy = types.SimpleNamespace(host="127.0.0.1", port=22, server={"name": "srv1"})
    s = Sampler(dummy, on_alert=lambda title, msg: alerts.append((title, msg)), cpu_limit=80, ram_limit=85)

    for v in (85.0, 90.0):
        s.cpu.add(v)
        s._check_limits()
    assert alerts == []  # only 2 consecutive samples so far

    s.cpu.add(95.0)
    s._check_limits()
    assert len(alerts) == 1 and "CPU" in alerts[0][0]

    # cooldown prevents immediate repeat
    s.cpu.add(96.0)
    s._check_limits()
    assert len(alerts) == 1
