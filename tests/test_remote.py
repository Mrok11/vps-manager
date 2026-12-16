import pytest

from vpsmanager.remote import cron, files, firewall, logs, perf, quick, services
from vpsmanager.remote.firewall import Rule


# ------------------------------------------------------------------ perf
STAT1 = "cpu  100 0 100 800 0 0 0 0 0 0"
STAT2 = "cpu  200 0 200 900 0 0 0 0 0 0"


def test_cpu_usage():
    a, b = perf.parse_cpu_times(STAT1), perf.parse_cpu_times(STAT2)
    assert perf.cpu_usage(a, b) == pytest.approx(66.666, abs=0.01)
    assert perf.cpu_usage(a, a) == 0.0


def test_meminfo_and_ram_used():
    mem = perf.parse_meminfo("MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB\n")
    used, total = perf.ram_used(mem)
    assert total == 1000 * 1024 and used == 600 * 1024


def test_net_dev_skips_loopback():
    text = ("Inter-|   Receive\n face |bytes\n"
            "    lo: 999 1 0 0 0 0 0 0 999 1 0 0 0 0 0 0\n"
            "  eth0: 1000 1 0 0 0 0 0 0 2000 1 0 0 0 0 0 0\n"
            "docker0: 5 1 0 0 0 0 0 0 5 1 0 0 0 0 0 0\n")
    assert perf.parse_net_dev(text) == (1000, 2000)


def test_parse_df():
    text = ("Filesystem 1-blocks Used Available Capacity Mounted on\n"
            "/dev/nvme0n1p2 100000 70000 30000 70% /\n"
            "/dev/sda1 2000 1000 1000 50% /mnt/my disk\n")
    disks = perf.parse_df(text)
    assert disks[0].name == "nvme0n1p2" and disks[0].usage == 70.0 and disks[0].mount == "/"
    assert disks[1].mount == "/mnt/my disk"


def test_static_info():
    text = ("model name\t: Intel Xeon\n@@LSCPU\nSocket(s): 1\nCore(s) per socket: 2\nCPU(s): 4\nCPU max MHz: 3200.0\n"
            "@@MEM\nMemTotal: 2048 kB\n@@NAME\nPRETTY_NAME=\"Ubuntu 22.04\"\nvps1\n5.15\n")
    info = perf.parse_static(text)
    assert info["cpu_name"] == "Intel Xeon" and info["cores"] == "2" and info["threads"] == "4"
    assert info["mhz"] == "3.20" and info["os"] == "Ubuntu 22.04" and info["hostname"] == "vps1"


def test_metric_avg_peak():
    m = perf.Metric()
    for v in (10, 30, 20):
        m.add(v)
    assert m.avg == 20 and m.peak == 30 and m.last == 20


# ------------------------------------------------------------------ firewall
UFW_STATUS = """Status: active

To                         Action      From
--                         ------      ----
22/tcp                     ALLOW       Anywhere
443/tcp                    ALLOW       Anywhere
20000/udp                  ALLOW       Anywhere
80                         ALLOW       Anywhere
22/tcp (v6)                ALLOW       Anywhere (v6)
OpenSSH                    ALLOW       Anywhere
"""


def test_parse_ufw_status():
    enabled, rules = firewall.parse_ufw_status(UFW_STATUS)
    assert enabled
    keys = {(r.port, r.proto) for r in rules}
    assert keys == {("22", "tcp"), ("443", "tcp"), ("20000", "udp"), ("80", "both")}


def test_parse_ufw_status_inactive():
    enabled, rules = firewall.parse_ufw_status("Status: inactive\n")
    assert not enabled and rules == []


def test_parse_ufw_added():
    text = ("Added user rules (see 'ufw status' for running firewall):\n"
            "ufw allow 22/tcp\nufw allow 80/tcp\nufw allow 80/udp\n"
            "ufw allow from 1.2.3.4 to any port 5432 proto tcp\n"
            "ufw allow from 5.6.7.8 to any port 5432 proto tcp\n")
    rules = {(r.port, r.proto, r.source) for r in firewall.parse_ufw_added(text)}
    assert ("22", "tcp", "Any") in rules
    assert ("80", "both", "Any") in rules
    assert ("5432", "tcp", "1.2.3.4, 5.6.7.8") in rules


def test_build_rule_commands():
    assert firewall.build_rule_commands(Rule("443", "tcp")) == ["ufw allow 443/tcp"]
    assert firewall.build_rule_commands(Rule("53", "both")) == ["ufw allow 53/tcp", "ufw allow 53/udp"]
    assert firewall.build_rule_commands(Rule("80", "tcp", "1.1.1.1, 2.2.2.2"), "delete") == [
        "ufw delete allow from 1.1.1.1 to any port 80 proto tcp",
        "ufw delete allow from 2.2.2.2 to any port 80 proto tcp"]


def test_validate_port():
    assert firewall.validate_port(" 8080 ") == "8080"
    assert firewall.validate_port("8000-8100") == "8000:8100"
    for bad in ("0", "65536", "abc", "9000:8000", ""):
        with pytest.raises(ValueError):
            firewall.validate_port(bad)


def test_parse_ip_list():
    assert firewall.parse_ip_list("1.2.3.4\n# comment\n10.0.0.0/8\n") == ["1.2.3.4", "10.0.0.0/8"]
    with pytest.raises(ValueError):
        firewall.parse_ip_list("not-an-ip")
    with pytest.raises(ValueError):
        firewall.parse_ip_list("\n\n")


def test_ssh_rule_detection():
    assert firewall.is_ssh_rule(Rule("22", "tcp"), 22)
    assert firewall.is_ssh_rule(Rule("20:30", "tcp"), 22)
    assert not firewall.is_ssh_rule(Rule("443", "tcp"), 22)


# ------------------------------------------------------------------ services
SYSTEMD = """Id=nginx.service
MainPID=123
ActiveState=active
SubState=running
UnitFileState=enabled

Id=cron.service
MainPID=0
ActiveState=inactive
SubState=dead
UnitFileState=disabled

Id=getty@.service
MainPID=0
ActiveState=inactive
UnitFileState=static
@@PS
  123  1.5  2.5
    1  0.0  0.1
"""


def test_parse_systemd():
    items = services.parse_systemd(SYSTEMD)
    names = [i.name for i in items]
    assert names == ["cron", "nginx"]
    nginx = items[1]
    assert nginx.running and nginx.cpu == 1.5 and nginx.ram == 2.5 and nginx.autostart
    assert not items[0].running and not items[0].autostart


def test_parse_docker():
    text = "web|running|abc\ndb|exited|def\n@@STATS\nweb|1.50%|10.00%\n@@RESTART\n/web|always\n/db|no\n"
    items = services.parse_docker(text)
    web = next(i for i in items if i.name == "web")
    db = next(i for i in items if i.name == "db")
    assert web.running and web.cpu == 1.5 and web.ram == 10.0 and web.autostart
    assert not db.running and not db.autostart and db.status == "Exited"


# ------------------------------------------------------------------ cron
def test_cron_roundtrip():
    task = cron.Task("Backup DB", "03:00", "/root/file.sh", True)
    line = cron.render_line(task)
    assert line.startswith("0 3 * * * /root/file.sh")
    parsed = cron.parse_line(line)
    assert parsed == task
    off = cron.parse_line(cron.render_line(cron.Task("x", "23:59", "/a.sh", False)))
    assert off and not off.active and off.time == "23:59"


def test_cron_keeps_foreign_lines():
    existing = "MAILTO=root\n*/5 * * * * /usr/bin/other\n0 3 * * * /old.sh >> /var/log/script.log 2>&1 # vpsm:Old\n"
    new = cron.rebuild_crontab(existing, [cron.Task("New", "01:30", "/new.sh")])
    assert "MAILTO=root" in new and "/usr/bin/other" in new
    assert "vpsm:Old" not in new and "vpsm:New" in new
    assert new.endswith("\n")


def test_cron_time_validation():
    assert cron.validate_time("9:05") == (9, 5)
    for bad in ("24:00", "12:60", "abc", "1200", ""):
        with pytest.raises(ValueError):
            cron.validate_time(bad)


# ------------------------------------------------------------------ logs
def test_log_classify_and_filter():
    lines = ["ok started", "WARNING disk almost full", "ERROR failed to bind", "Connection denied"]
    assert [logs.classify(l) for l in lines] == ["Info", "Warning", "Error", "Error"]
    got = logs.filter_lines(lines, {"Error"})
    assert [l for _, l in got] == ["ERROR failed to bind", "Connection denied"]
    got = logs.filter_lines(lines, {"Info", "Warning", "Error"}, "disk")
    assert len(got) == 1
    assert logs.DEFAULT_LOGS[0] == logs.SYSTEM_JOURNAL
    assert "journalctl" in logs._system_read_cmd(200) and "/var/log/syslog" in logs._system_read_cmd(200)


# ------------------------------------------------------------------ files
def test_protected_paths():
    assert files.is_protected("/etc") and files.is_protected("/etc/") and files.is_protected("/var/../etc")
    assert not files.is_protected("/etc/nginx/nginx.conf")
    assert not files.is_protected("/home/user/etc")


def test_norm_and_parent():
    assert files.norm("a/b/../c") == "/a/c"
    assert files.parent("/a/b") == "/a" and files.parent("/") == "/"


def test_text_codec_roundtrip():
    doc = files.decode_text("привет\r\nмир\r\n".encode("utf-8"))
    assert doc.eol == "CRLF" and doc.text == "привет\nмир\n" and doc.encoding == "utf-8"
    assert files.encode_text(doc.text, "utf-8", "CRLF") == "привет\r\nмир\r\n".encode("utf-8")
    doc = files.decode_text("привет".encode("cp1251"))
    assert doc.encoding == "cp1251" and doc.text == "привет"


def test_format_size():
    assert files.format_size(0) == "0 B" and files.format_size(2 * 1024 * 1024) == "2.00 MB"


def test_file_operations_write_to_server_log():
    import io, threading
    from vpsmanager.ssh import Result

    events = []

    class DummySFTP:
        def mkdir(self, p): pass
        def rename(self, a, b): pass
        def remove(self, p): pass
        def open(self, p, mode="wb"):
            class F(io.BytesIO):
                def __enter__(s): return s
                def __exit__(s, *a): pass
            return F()

    class DummyConn:
        sftp_lock = threading.RLock()
        def sftp(self): return DummySFTP()
        def run(self, cmd, **kw): return Result(0, "", "")
        def log_event(self, file, level, msg): events.append((file, level, msg))

    c = DummyConn()
    files.mkdir(c, "/tmp/demo")
    files.create_file(c, "/tmp/demo/a.txt")
    files.rename(c, "/tmp/demo/a.txt", "/tmp/demo/b.txt")
    files.delete(c, "/tmp/demo/b.txt", False)
    files.delete(c, "/tmp/demo", True)

    msgs = [m for f, lvl, m in events if f == logs.SERVER_LOG and lvl == "info"]
    assert "Folder created: /tmp/demo" in msgs
    assert "File created: /tmp/demo/a.txt" in msgs
    assert "Renamed: /tmp/demo/a.txt -> /tmp/demo/b.txt" in msgs
    assert "File deleted: /tmp/demo/b.txt" in msgs
    assert "Folder deleted: /tmp/demo" in msgs


# ------------------------------------------------------------------ quick
def test_quick_port_validation():
    assert quick.validate_port("", 80) == 80
    assert quick.validate_port("8081", 80) == 8081
    for bad in ("0", "70000", "x"):
        with pytest.raises(ValueError):
            quick.validate_port(bad, 80)


def test_quick_scripts_contain_port():
    assert "PORT=8081" in quick.nginx_script(8081)
    assert "PORT=20000" in quick.wireguard_script(20000, "1.2.3.4")
    assert "ENDPOINT=1.2.3.4" in quick.wireguard_script(20000, "1.2.3.4")
    fb = quick.filebrowser_script(8080, "pa ss")
    assert "PORT=8080" in fb and "'pa ss'" in fb
    # f-string braces must be rendered as plain shell braces
    assert "{{" not in quick.nginx_script(80) and "{{" not in quick.wireguard_script(1, "h")


def test_extract_client_config():
    lines = ["x", quick.CLIENT_BEGIN, "[Interface]", "PrivateKey = k", quick.CLIENT_END, "System: Done!"]
    assert quick.extract_client_config(lines) == "[Interface]\nPrivateKey = k\n"
    assert quick.extract_client_config(["nothing"]) is None
