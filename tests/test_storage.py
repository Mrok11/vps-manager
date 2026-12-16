import zipfile

import pytest

from vpsmanager import i18n, secrets_store
from vpsmanager.storage import DEFAULT_SETTINGS, Storage
from vpsmanager.ui.theme import THEME_PRESETS, Theme, match_preset, normalize_color


@pytest.fixture
def st(tmp_path):
    return Storage(tmp_path)


def test_settings_defaults_and_reset(st):
    assert st.get_settings() == DEFAULT_SETTINGS
    s = st.get_settings()
    s.update(language="ru", bg_color="#000000", font="Times New Roman")
    st.save_settings(s)
    assert st.get_settings()["language"] == "ru"
    st.reset_theme()
    after = st.get_settings()
    assert after["language"] == "ru" and after["bg_color"] == DEFAULT_SETTINGS["bg_color"] and after["font"] == "Default"
    st.reset_settings()
    assert st.get_settings() == DEFAULT_SETTINGS


def test_server_crud_and_password_not_plain(st, tmp_path):
    srv = st.add_server({"name": "s1", "host": "1.1.1.1", "port": 22, "user": "root", "auth": "password", "password": "secret!"})
    assert st.list_servers()[0]["password"] == "secret!"
    raw = (tmp_path / "servers.json").read_text(encoding="utf-8")
    assert "secret!" not in raw
    srv["name"] = "renamed"
    st.update_server(srv)
    assert st.list_servers()[0]["name"] == "renamed"
    assert st.next_default_server_name() == "server №2"
    st.save_fw_rules(srv["id"], [{"port": "80"}])
    st.delete_server(srv["id"])
    assert st.list_servers() == [] and st.get_fw_rules(srv["id"]) == []


def test_secrets_roundtrip():
    for text in ("", "pass", "пароль✓"):
        assert secrets_store.unprotect(secrets_store.protect(text)) == text


def test_scripts_library(st, tmp_path):
    st.write_script("a.sh", "echo 1\r\n")
    assert st.read_script("a.sh") == "echo 1\n"  # CRLF -> LF for bash
    assert st.new_script_name("deploy") == "deploy.sh"
    st.rename_script("a.sh", "b.sh")
    assert [s["name"] for s in st.list_scripts()] == ["b.sh"]
    with pytest.raises(FileExistsError):
        st.write_script("c.sh", "")
        st.rename_script("b.sh", "c.sh")
    src = tmp_path / "ext.sh"
    src.write_bytes(b"echo ext\r\n")
    assert st.import_script(str(src)) == "ext.sh"
    assert st.read_script("ext.sh") == "echo ext\n"
    st.delete_script("ext.sh")
    assert not st.script_exists("ext.sh")
    with pytest.raises(ValueError):
        st.script_path("..")


def test_script_name_is_sanitised(st):
    assert st.script_path("../../evil.sh").parent == st.scripts_dir


def test_keys(st):
    k = st.add_key("k1", "C:/x/id", "SHA256:abc")
    assert st.get_key(k["id"])["name"] == "k1"
    st.delete_key(k["id"])
    assert st.list_keys() == []


def test_backup_create_restore_delete(st, tmp_path):
    st.add_server({"name": "s1", "host": "h", "password": ""})
    st.write_script("x.sh", "echo x\n")
    path = st.create_backup("first")
    assert zipfile.is_zipfile(path)
    with pytest.raises(FileExistsError):
        st.create_backup("first")
    st.delete_script("x.sh")
    st._servers.save([])
    st.restore_backup("first")
    assert st.list_servers()[0]["name"] == "s1" and st.script_exists("x.sh")
    assert st.list_backups()[0]["name"] == "first"
    # import
    bad = tmp_path / "bad.zip"
    bad.write_text("nope")
    with pytest.raises(ValueError):
        st.import_backup(str(bad))
    st.import_backup(str(path))
    assert len(st.list_backups()) == 2
    st.delete_backup("first")
    assert len(st.list_backups()) == 1


def test_i18n():
    i18n.set_language("ru")
    try:
        assert i18n.t("Yes") == "Да"
        assert i18n.t("Unknown text") == "Unknown text"
        assert "[a, b]" in i18n.t("You want to delete: [{name}, {ip}]?", name="a", ip="b")
    finally:
        i18n.set_language("en")
    assert i18n.t("Yes") == "Yes"


def test_color_parsing():
    assert normalize_color("#FFF") == "#ffffff"
    assert normalize_color("00ff00") == "#00ff00"
    assert normalize_color("#12345") is None and normalize_color("red") is None
    assert Theme().dark and not Theme(bg="#ffffff", fg="#000000").dark
    assert match_preset(*THEME_PRESETS["Dark (3x-ui)"]) == "Dark (3x-ui)"
    assert match_preset(*THEME_PRESETS["Light (3x-ui)"]) == "Light (3x-ui)"
    assert not Theme(bg=THEME_PRESETS["Light (3x-ui)"][0], fg=THEME_PRESETS["Light (3x-ui)"][1]).dark
    assert match_preset("#123456", "#654321") is None
