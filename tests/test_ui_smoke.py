"""GUI smoke test: every page is built against a fake server connection (no real SSH needed)."""
import io
import stat
import time
import types

import pytest

tk = pytest.importorskip("tkinter")

from vpsmanager.remote.perf import Sampler
from vpsmanager.ssh import Result
from vpsmanager.storage import Storage

STAT_A = "cpu  100 0 100 800 0 0 0 0 0 0"
STAT_B = "cpu  200 0 200 900 0 0 0 0 0 0"
MEM = "MemTotal: 2048000 kB\nMemFree: 100000 kB\nMemAvailable: 1000000 kB\n"
NET = "Inter-|\n face |\n  eth0: 1000 1 0 0 0 0 0 0 2000 1 0 0 0 0 0 0\n"
DF = "Filesystem 1-blocks Used Available Capacity Mounted on\n/dev/nvme0n1p2 100000000000 70000000000 30000000000 70% /\n"
UFW = "Status: active\n\nTo Action From\n22/tcp ALLOW Anywhere\n443/tcp ALLOW Anywhere\n"
UFW_ADDED = "Added user rules (see 'ufw status' for running firewall):\nufw allow 22/tcp\nufw allow 443/tcp\n"
SYSTEMD = "Id=nginx.service\nMainPID=5\nActiveState=active\nUnitFileState=enabled\n\n@@PS\n 5 1.0 2.0\n"
DOCKER = "web|running|abc\n@@STATS\nweb|1.0%|2.0%\n@@RESTART\n/web|always\n"
LOG = "2026-12-10 10:00:00 [INFO] started\n2026-12-10 10:01:00 [WARNING] disk\n2026-12-10 10:02:00 [ERROR] boom\n"


class FakeSFTP:
    def __init__(self):
        self.files = {"/home/u/readme.txt": b"hello\nworld\n"}

    def normalize(self, p):
        return "/home/u"

    def listdir_attr(self, path):
        import paramiko
        out = []
        for name, mode, size in (("docs", stat.S_IFDIR | 0o755, 4096), ("readme.txt", stat.S_IFREG | 0o644, 12)):
            a = paramiko.SFTPAttributes()
            a.filename, a.st_mode, a.st_size, a.st_mtime = name, mode, size, time.time()
            out.append(a)
        return out

    def stat(self, p):
        import paramiko
        a = paramiko.SFTPAttributes()
        a.st_mode, a.st_size = stat.S_IFREG | 0o644, len(self.files.get(p, b""))
        return a

    def open(self, path, mode="rb"):
        fs = self

        class F(io.BytesIO):
            def __enter__(s):
                return s

            def __exit__(s, *a):
                if "w" in mode:
                    fs.files[path] = s.getvalue()

        return F(self.files.get(path, b"") if "r" in mode else b"")


class FakeConn:
    user = "root"
    host = "127.0.0.1"
    port = 22
    sftp_lock = __import__("threading").RLock()
    alive = True
    server = {"id": "sid", "name": "Test", "host": "127.0.0.1", "port": 22, "user": "root"}

    def __init__(self):
        self.sftp_obj = FakeSFTP()
        self.crontab = ""
        self.log_text = LOG
        self.samples = iter([STAT_A, STAT_B, STAT_B, STAT_B])
        self.last = STAT_B

    def sftp(self):
        return self.sftp_obj

    def run(self, cmd, timeout=30, sudo=False, stdin=""):
        if "/proc/stat" in cmd and "@@MEM" in cmd:
            try:
                self.last = next(self.samples)
            except StopIteration:
                pass
            return Result(0, f"{self.last}\n@@MEM\n{MEM}@@NET\n{NET}@@DF\n{DF}", "")
        if cmd.startswith("grep -m1 'model name'"):
            return Result(0, "model name : Fake CPU\n@@LSCPU\nCPU(s): 4\nCore(s) per socket: 2\nSocket(s): 1\n@@MEM\nMemTotal: 2048000 kB\n@@NAME\nPRETTY_NAME=\"Fake OS\"\nfake\n1.0\n", "")
        if cmd.startswith("df -P"):
            return Result(0, DF, "")
        if cmd == "command -v ufw":
            return Result(0, "/usr/sbin/ufw", "")
        if cmd == "ufw status":
            return Result(0, UFW, "")
        if cmd == "ufw show added":
            return Result(0, UFW_ADDED, "")
        if cmd.startswith("ufw "):
            return Result(0, "Rule added", "")
        if cmd.startswith("systemctl show"):
            return Result(0, SYSTEMD, "")
        if "docker ps" in cmd:
            return Result(0, DOCKER, "")
        if cmd.startswith("tail -n") or "journalctl -n" in cmd:
            return Result(0, self.log_text, "")
        if "/var/log/syslog" in cmd and "ls -1 /var/log" in cmd:
            return Result(0, "/var/log/syslog\n/var/log/auth.log\n", "")
        if cmd.startswith("crontab -l"):
            return Result(0, self.crontab, "")
        if cmd == "crontab -":
            self.crontab = stdin
            return Result(0, "", "")
        return Result(0, "", "")

    def stream(self, cmd, on_line, sudo=False, stdin="", stop=None):
        on_line("line from " + cmd)
        return 0

    def run_script(self, text, on_line, sudo=False, stop=None):
        on_line("script ran")
        return 0

    def log_event(self, file, level, message):
        self.log_text += f"2026-12-13 12:00:00 [{level.upper()}] {message}\n"


def pump(app, seconds=1.0):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update()
        time.sleep(0.02)


@pytest.fixture(scope="module")
def shared_app(tmp_path_factory):
    root_dir = tmp_path_factory.mktemp("vps_ui")
    from vpsmanager.ui.app import App
    try:
        a = App(Storage(root_dir))
    except tk.TclError:
        pytest.skip("no display available")
    a.root.withdraw()
    yield a
    try:
        a.quit()
    except tk.TclError:
        pass


@pytest.fixture
def app(shared_app, tmp_path, monkeypatch):
    monkeypatch.setenv("VPS_MANAGER_HOME", str(tmp_path))
    monkeypatch.setattr("vpsmanager.ssh.ping_host", lambda host, port=22, timeout=2.0: ("online", 12))
    monkeypatch.setattr("vpsmanager.remote.perf.ping_host", lambda host, port=22, timeout=2.0: ("online", 12))
    monkeypatch.setattr("vpsmanager.ui.views.ping_host", lambda host, port=22, timeout=2.0: ("online", 12))
    shared_app.session = None
    shared_app.storage = Storage(tmp_path)
    shared_app.settings = shared_app.storage.get_settings()
    shared_app.reapply()
    yield shared_app
    shared_app.session = None
    if shared_app.settings_win is not None:
        try:
            shared_app.settings_win.destroy()
        except tk.TclError:
            pass
        shared_app.settings_win = None


def make_session(app):
    conn = FakeConn()
    sampler = Sampler(conn)
    sampler.sample()
    sampler.sample()
    return types.SimpleNamespace(conn=conn, sampler=sampler, name="Test", host="127.0.0.1", closed=False,
                                 server=conn.server | {"user": "root"}, storage=app.storage, close=lambda: None)


def test_all_pages_render(app):
    app.storage.add_server({"name": "s1", "host": "127.0.0.1", "port": 1, "user": "root", "auth": "password", "password": "x"})
    app.build()
    pump(app, 0.5)
    sess = make_session(app)
    sess.server["id"] = "sid"
    app.session = sess
    app.build()
    view = app.view
    from vpsmanager.ui.views import ServerView
    assert isinstance(view, ServerView)

    view.show("files")
    pump(app)
    files = view.pages["files"]
    assert set(files.entries) == {"docs", "readme.txt"}
    assert files.path == "/home/u"

    # Creating a folder inside a file must show an error and return None; inside a dir returns its path
    errors = []
    monkey_orig = __import__("vpsmanager.ui.pages.files", fromlist=["message"]).message
    import vpsmanager.ui.pages.files as files_mod
    files_mod.message = lambda parent, text, error=False: errors.append((text, error))
    try:
        assert files._target_dir("readme.txt", "folder") is None
        assert errors and errors[-1][1] is True and "readme.txt" in errors[-1][0]
        assert files._target_dir("docs", "folder") == "/home/u/docs"
        assert files._target_dir(None, "folder") == "/home/u"
    finally:
        files_mod.message = monkey_orig

    view.show("performance")
    pump(app, 1.5)
    perf_page = view.pages["performance"]
    assert "Usage" in perf_page.cpu.big.get() and "%" in perf_page.ram.big.get()

    view.show("logs")
    pump(app)
    logs = view.pages["logs"]
    assert "boom" in logs.text.get("1.0", "end")
    logs.level_vars["Error"].set(False)
    logs.render()
    assert "boom" not in logs.text.get("1.0", "end")
    logs.level_vars["Error"].set(True)

    # Switch away, log a new event (e.g. file operation), and return to Logs -> auto-reloaded
    view.show("files")
    sess.conn.log_event("/var/log/server.log", "info", "Folder deleted: /home/u/testdir")
    view.show("logs")
    pump(app)
    assert "Folder deleted: /home/u/testdir" in logs.text.get("1.0", "end")

    view.show("quick")
    pump(app, 0.3)
    assert len(view.pages["quick"].items) == 3

    view.show("firewall")
    pump(app)
    fw = view.pages["firewall"]
    assert {r.port for r in fw.rules} == {"22", "443"}
    assert fw.state_var.get() == "on"

    view.show("services")
    pump(app)
    assert "system:nginx" in view.pages["services"].items

    view.pages["services"].kind.set("all")
    view.pages["services"].reload()
    pump(app)
    assert "docker:web" in view.pages["services"].items

    app.storage.write_script("hello.sh", "echo hi\n")
    view.show("scripts")
    pump(app, 0.3)
    assert view.pages["scripts"].table.tree.exists("hello.sh")

    view.show("cron")
    pump(app)
    cron = view.pages["cron"]
    from vpsmanager.remote import cron as rcron
    cron.cron.save([rcron.Task("Backup", "03:00", "/root/x.sh")])
    cron.reload()
    pump(app)
    assert cron.table.tree.exists("Backup")
    cron.toggle("Backup")
    pump(app)
    assert not cron.task("Backup").active


def test_editor_save_roundtrip(app):
    from vpsmanager.remote import files as rfiles
    from vpsmanager.ui.pages.editor import EditorWindow
    saved = []
    win = EditorWindow(app, "a.conf", rfiles.TextDoc("a\nb\n"), saved.append)
    win.withdraw()
    pump(app, 0.2)
    assert win.numbers.get("1.0", "end-1c").split() == ["1", "2", "3"]
    win.text.insert("end", "c")
    win.find_var.set("b")
    win.find_next()
    win.save()
    pump(app, 0.5)
    assert saved and saved[0].text.startswith("a\nb\nc")
    assert "Data saved" in win.toast_badge.cget("text")
    assert win.toast_badge.winfo_manager() == "place"
    win.dirty = False
    win.destroy()


def test_theme_and_language_switch(app):
    app.settings.update(language="ru", font="Times New Roman", bg_color="#202020", fg_color="#eeeeee")
    app.reapply()
    pump(app, 0.2)
    from vpsmanager import i18n
    assert i18n.get_language() == "ru" and app.theme.dark
    app.open_settings(1)
    pump(app, 0.2)
    assert app.settings_win is not None
    app.settings_win.select_preset("Light (3x-ui)")
    pump(app, 0.2)
    assert not app.theme.dark

    app.settings_win.nb.select(2)
    app.storage.create_backup("alpha_bk")
    app.storage.create_backup("beta_bk")
    app.settings_win.reload_backups()
    app.settings_win.b_table.filter("alpha")
    assert list(app.settings_win.b_table.tree.get_children()) == ["alpha_bk"]

    app.storage.add_key("work_key", "C:/k1", "SHA256:1")
    app.storage.add_key("home_key", "C:/k2", "SHA256:2")
    app.settings_win.reload_keys()
    app.settings_win.k_table.filter("work")
    assert len(app.settings_win.k_table.tree.get_children()) == 1

    app.settings_win.destroy()
    app.settings["language"] = "en"
    app.reapply()
    assert i18n.get_language() == "en"
