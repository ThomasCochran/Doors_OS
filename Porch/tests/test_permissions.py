# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from conftest import APP_IDS, FIXTURES, flathub_api_fixture
from porch.core.metadata import parse_metadata
from porch.core.permissions import (
    DEVICES,
    FEATURES,
    SHARED,
    SOCKETS,
    Category,
    PermissionSet,
    Risk,
    grouped,
    overall_risk,
    summary_line,
    translate,
    translate_bus_name,
    translate_filesystem,
)


def perms(**kwargs):
    return translate(PermissionSet(**kwargs), "org.example.App")


# Every entry in every table, one test each.
@pytest.mark.parametrize(
    "kind, table, value",
    [("shared", SHARED, v) for v in SHARED]
    + [("sockets", SOCKETS, v) for v in SOCKETS]
    + [("devices", DEVICES, v) for v in DEVICES]
    + [("features", FEATURES, v) for v in FEATURES],
)
def test_every_table_entry(kind, table, value):
    (p,) = perms(**{kind: [value]})
    assert p.known
    assert p.key == f"{kind}={value}"
    assert p.text == table[value][0]
    assert p.text[0].isupper()
    assert isinstance(p.risk, Risk)


@pytest.mark.parametrize(
    "value, text, risk",
    [
        ("network", "Can connect to the internet", Risk.MEDIUM),
        ("ipc", None, Risk.LOW),
    ],
)
def test_shared(value, text, risk):
    (p,) = perms(shared=[value])
    assert p.risk == risk
    if text:
        assert p.text == text


def test_roadmap_examples():
    assert translate_filesystem("home").text == "Can see and change all files in your home folder"
    (dev,) = perms(devices=["all"])
    assert dev.text == "Can use your webcam, microphone, and other devices"
    assert dev.risk == Risk.HIGH
    (net,) = perms(shared=["network"])
    assert net.category == Category.INTERNET


@pytest.mark.parametrize(
    "entry, needle, risk, category",
    [
        ("host", "all your files", Risk.HIGH, Category.FILES),
        ("host:ro", "Can see all your files", Risk.HIGH, Category.FILES),
        ("host-os", "programs and libraries", Risk.HIGH, Category.FILES),
        ("host-etc", "configuration", Risk.HIGH, Category.FILES),
        ("home", "home folder", Risk.HIGH, Category.FILES),
        ("home:ro", "Can see all files in your home folder", Risk.HIGH, Category.FILES),
        ("xdg-download", "Downloads folder", Risk.MEDIUM, Category.FILES),
        ("xdg-documents", "Documents folder", Risk.MEDIUM, Category.FILES),
        ("xdg-pictures:ro", "Can see files in your Pictures folder", Risk.LOW, Category.FILES),
        ("xdg-music:ro", "Music folder", Risk.LOW, Category.FILES),
        ("xdg-videos", "Videos folder", Risk.MEDIUM, Category.FILES),
        ("xdg-desktop", "Desktop folder", Risk.MEDIUM, Category.FILES),
        ("xdg-templates", "Templates folder", Risk.MEDIUM, Category.FILES),
        ("xdg-public-share", "Public folder", Risk.MEDIUM, Category.FILES),
        ("xdg-download/Games", "“Games” folder inside your Downloads", Risk.MEDIUM, Category.FILES),
        ("xdg-config", "settings of all your apps", Risk.HIGH, Category.FILES),
        ("xdg-config/kdeglobals:ro", "~/.config/kdeglobals", Risk.LOW, Category.FILES),
        ("xdg-data/applications", "~/.local/share/applications", Risk.MEDIUM, Category.FILES),
        ("xdg-cache", "cached files", Risk.HIGH, Category.FILES),
        ("xdg-run/pipewire-0", "PipeWire", Risk.MEDIUM, Category.HARDWARE),
        ("xdg-run/pipewire-0:ro", "PipeWire", Risk.MEDIUM, Category.HARDWARE),
        ("xdg-run/gvfsd", "network shares", Risk.MEDIUM, Category.FILES),
        ("xdg-run/discord-ipc-3", "Discord", Risk.LOW, Category.SYSTEM),
        ("xdg-run/something", "background service", Risk.MEDIUM, Category.SYSTEM),
        ("/media", "USB sticks", Risk.HIGH, Category.FILES),
        ("/run/media:ro", "USB sticks", Risk.MEDIUM, Category.FILES),
        ("~/Games", "~/Games", Risk.MEDIUM, Category.FILES),
        ("home/.steam:create", "~/.steam", Risk.MEDIUM, Category.FILES),
        ("/opt/thing", "/opt/thing", Risk.MEDIUM, Category.FILES),
        ("/dev/bus/usb", "/dev/bus/usb", Risk.HIGH, Category.FILES),
        ("/run/media/me/stick", "USB sticks", Risk.HIGH, Category.FILES),
        ("/home", "/home", Risk.HIGH, Category.FILES),  # everyone's home folders
        ("/variety", "/variety", Risk.MEDIUM, Category.FILES),  # not /var
        ("~/.ssh", "SSH keys", Risk.HIGH, Category.FILES),
        ("~/.ssh:ro", "SSH keys", Risk.HIGH, Category.FILES),
        ("home/.gnupg/private-keys-v1.d", "GPG keys", Risk.HIGH, Category.FILES),
        ("~/.var/app", "other apps", Risk.HIGH, Category.FILES),
        ("~/.local/share/flatpak/overrides", "sandbox", Risk.HIGH, Category.FILES),
        ("~/.config/autostart", "start when you log in", Risk.HIGH, Category.FILES),
        ("~/.sshfs-mounts", "~/.sshfs-mounts", Risk.MEDIUM, Category.FILES),  # not ~/.ssh
    ],
)
def test_filesystems(entry, needle, risk, category):
    p = translate_filesystem(entry)
    assert needle in p.text, p.text
    assert p.risk == risk
    assert p.category == category
    assert p.known


@pytest.mark.parametrize("entry", ["weird-thing", "home:sometimes", "xdg-nonsense"])
def test_unknown_filesystems(entry):
    p = translate_filesystem(entry)
    assert not p.known
    assert p.text == f"Porch doesn't recognize this permission: filesystems={entry}"


@pytest.mark.parametrize(
    "kind, value",
    [
        ("shared", "time-travel"),
        ("sockets", "telepathy"),
        ("devices", "toaster"),
        ("features", "superpowers"),
    ],
)
def test_unknown_values(kind, value):
    (p,) = perms(**{kind: [value]})
    assert not p.known
    assert "doesn't recognize" in p.text
    assert p.risk == Risk.MEDIUM


def test_revoked_entries_are_ignored():
    assert perms(filesystems=["!home"], shared=["!network"]) == []


def test_duplicates_removed():
    assert len(perms(shared=["network", "network"])) == 1


def test_fallback_x11_hidden_when_redundant():
    keys = {p.key for p in perms(sockets=["x11", "wayland", "fallback-x11"])}
    assert "sockets=fallback-x11" not in keys
    keys = {p.key for p in perms(sockets=["wayland", "fallback-x11"])}
    assert "sockets=fallback-x11" in keys


@pytest.mark.parametrize(
    "name, risk, needle",
    [
        ("org.freedesktop.Flatpak", Risk.HIGH, "outside its sandbox"),
        ("org.freedesktop.secrets", Risk.HIGH, "passwords"),
        ("org.kde.kwalletd5", Risk.HIGH, "KDE Wallet"),
        ("org.freedesktop.Notifications", Risk.LOW, "notifications"),
        ("org.freedesktop.ScreenSaver", Risk.LOW, "sleep"),
        ("org.kde.StatusNotifierWatcher", Risk.LOW, "tray"),
        ("org.gtk.vfs.*", Risk.MEDIUM, "network shares"),
        ("org.kde.kwin.Screenshot", Risk.HIGH, "screenshots"),
        ("com.canonical.AppMenu.Registrar", Risk.LOW, "menu"),
        ("org.gnome.SettingsDaemon.MediaKeys", Risk.LOW, "media keys"),
        ("ca.desrt.dconf", Risk.MEDIUM, "desktop settings"),
        ("org.example.Unknown", Risk.MEDIUM, "another program on your desktop: org.example."),
    ],
)
def test_session_talk(name, risk, needle):
    p = translate_bus_name(name, "talk", system=False)
    assert p.risk == risk
    assert needle in p.text


@pytest.mark.parametrize(
    "name, risk, needle",
    [
        ("org.freedesktop.NetworkManager", Risk.MEDIUM, "network settings"),
        ("org.freedesktop.UDisks2", Risk.HIGH, "disks"),
        ("org.freedesktop.UPower", Risk.LOW, "battery"),
        ("org.freedesktop.GeoClue2", Risk.HIGH, "where you are"),
        ("org.example.Thing", Risk.MEDIUM, "a system service"),
    ],
)
def test_system_talk(name, risk, needle):
    p = translate_bus_name(name, "talk", system=True)
    assert p.risk == risk
    assert needle in p.text


def test_own_names():
    assert translate_bus_name("org.example.App.Helper", "own", False, "org.example.App").risk == 1
    assert "media controls" in translate_bus_name("org.mpris.MediaPlayer2.vlc", "own", False).text
    assert "org.other" in translate_bus_name("org.other", "own", False).text


def test_grouping_and_order():
    items = perms(shared=["network"], filesystems=["xdg-music:ro", "home"], devices=["dri"])
    groups = grouped(items)
    assert [c for c, _ in groups] == [Category.FILES, Category.INTERNET, Category.HARDWARE]
    files = groups[0][1]
    assert files[0].risk == Risk.HIGH  # riskiest first


def test_summary_line():
    items = perms(shared=["network"], filesystems=["xdg-documents"])
    assert summary_line(items) == "This app can access the internet and your Documents folder."
    assert summary_line(perms(sockets=["wayland"])) == "This app doesn't need any special access."
    assert summary_line([]) == "This app doesn't need any special access."
    assert "doesn't recognize" in summary_line(perms(sockets=["telepathy"]))
    many = perms(
        shared=["network"],
        filesystems=["home", "xdg-music", "xdg-videos"],
        devices=["all"],
        sockets=["ssh-auth"],
    )
    assert "2 other things" in summary_line(many)


def test_overall_risk():
    assert overall_risk([]) == Risk.LOW
    assert overall_risk(perms(filesystems=["home"])) == Risk.HIGH


@pytest.mark.parametrize("app_id", APP_IDS)
def test_real_apps_metadata_and_flathub_json_agree(app_id):
    meta = parse_metadata((FIXTURES / "metadata" / f"{app_id}.metadata").read_bytes())
    from_meta = translate(PermissionSet.from_metadata(meta), app_id)
    api = flathub_api_fixture(app_id, "summary")["metadata"]["permissions"]
    from_api = translate(PermissionSet.from_flathub_json(api), app_id)
    # Flathub's JSON leaves out a few sections (features, persistent, system bus),
    # which is why Porch prefers the real metadata file.
    assert {p.key for p in from_api} <= {p.key for p in from_meta}
    assert all(p.known for p in from_meta), [p.key for p in from_meta if not p.known]
    assert summary_line(from_meta).startswith("This app")


def test_firefox_wording():
    meta = parse_metadata((FIXTURES / "metadata" / "org.mozilla.firefox.metadata").read_bytes())
    items = translate(PermissionSet.from_metadata(meta), "org.mozilla.firefox")
    texts = " / ".join(p.text for p in items)
    assert "Can connect to the internet" in texts
    assert "Downloads folder" in texts
