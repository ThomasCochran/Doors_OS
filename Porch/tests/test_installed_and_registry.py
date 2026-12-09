# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

import pytest

from porch import cli
from porch.core.errors import PorchError
from porch.core.installed import (
    InstalledApp,
    app_data_dir,
    app_data_size,
    app_from_ref,
    delete_app_data,
    filter_apps,
    find_icon,
    list_installed,
)
from porch.core.registry import Registry, RegistryEntry

APPS = [
    InstalledApp("org.gnome.Calculator", "Calculator", summary="Perform calculations"),
    InstalledApp("org.mozilla.firefox", "Firefox", summary="Fast, Private & Safe Web Browser"),
    InstalledApp("org.example.Tool", "Tool", kind="appimage"),
]


def test_filter_apps():
    assert [a.name for a in filter_apps(APPS, "")] == ["Calculator", "Firefox", "Tool"]
    assert [a.name for a in filter_apps(APPS, "fire")] == ["Firefox"]
    assert [a.name for a in filter_apps(APPS, "web browser")] == ["Firefox"]
    assert [a.name for a in filter_apps(APPS, "APPIMAGE")] == ["Tool"]
    assert filter_apps(APPS, "nothing-matches") == []


def test_registry_roundtrip(isolated_xdg):
    reg = Registry()
    assert reg.entries() == []
    reg.add(RegistryEntry("org.example.Zed", "appimage", "Zed", "1.0", path="/x/Zed.AppImage"))
    reg.add(RegistryEntry("org.example.Alpha", "deb", "alpha", "2.0"))
    assert [e.name for e in Registry().entries()] == ["alpha", "Zed"]
    assert reg.get("org.example.Zed").path == "/x/Zed.AppImage"
    assert reg.remove("org.example.Zed").name == "Zed"
    assert reg.remove("org.example.Zed") is None
    assert str(isolated_xdg) in str(reg.path)


def test_corrupt_registry_is_moved_aside(isolated_xdg):
    reg = Registry()
    reg.path.parent.mkdir(parents=True)
    reg.path.write_text("{not json")
    assert reg.entries() == []
    assert list(reg.path.parent.glob("registry.broken-*"))
    reg.add(RegistryEntry("org.example.A", "appimage", "A"))
    assert len(reg.entries()) == 1


def test_registry_apps_are_listed(isolated_xdg):
    Registry().add(RegistryEntry("org.example.A", "appimage", "A Tool", "3.1"))
    apps = list_installed(installers=[], include_flatpak=False)
    assert [(a.name, a.kind_label) for a in apps] == [("A Tool", "AppImage")]


@pytest.mark.parametrize("bad", ["", "..", "../etc", "a/b", "nodots", "a..b/c", "/abs.olute"])
def test_app_data_dir_rejects_bad_ids(bad):
    with pytest.raises(PorchError):
        app_data_dir(bad)


def test_delete_app_data(isolated_xdg):
    folder = app_data_dir("org.example.App")
    assert str(folder).startswith(str(isolated_xdg))  # HOME is sandboxed in tests
    (folder / "config").mkdir(parents=True)
    (folder / "config" / "settings.ini").write_text("x" * 1000)
    assert app_data_size("org.example.App") == 1000
    assert delete_app_data("org.example.App") == 1000
    assert not folder.exists()
    assert delete_app_data("org.example.App") == 0


def test_delete_app_data_refuses_symlinks(isolated_xdg, tmp_path):
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "keep.txt").write_text("keep me")
    link = app_data_dir("org.example.Evil")
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(precious)
    with pytest.raises(PorchError):
        delete_app_data("org.example.Evil")
    assert (precious / "keep.txt").exists()


class FakeRef:
    def __init__(self, deploy):
        self.deploy = deploy

    def get_deploy_dir(self):
        return self.deploy

    def get_name(self):
        return "org.example.App"

    def get_appdata_name(self):
        return "Example"

    def get_appdata_version(self):
        return "1.2"

    def get_appdata_summary(self):
        return "Does things"

    def get_branch(self):
        return "stable"

    def get_installed_size(self):
        return 1234

    def get_origin(self):
        return "flathub"


def test_app_from_ref_and_icon(tmp_path):
    icon = tmp_path / "export/share/icons/hicolor/128x128/apps/org.example.App.png"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"png")
    app = app_from_ref(FakeRef(str(tmp_path)), "user")
    assert (app.name, app.version, app.installed_size) == ("Example", "1.2", 1234)
    assert app.icon_path == str(icon)
    assert app.scope_label == "just for you"
    assert find_icon(str(tmp_path / "nothing"), "x.y") == ""


def test_cli_list_json(isolated_xdg, monkeypatch, capsys):
    import json

    Registry().add(RegistryEntry("org.example.A", "appimage", "A Tool", "3.1"))
    monkeypatch.setattr("porch.core.installed.list_flatpak_apps", lambda installers=None: [])
    assert cli.main(["list", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["app_id"] == "org.example.A"


def test_cli_remove_delete_data(isolated_xdg, monkeypatch, capsys):
    from test_install_cli import FakeInstaller

    monkeypatch.setattr(cli, "make_installer", lambda args: FakeInstaller())
    monkeypatch.setattr(cli, "_cancellable_and_sigint", lambda: (None, lambda: None))
    folder = app_data_dir("org.gnome.Calculator")
    folder.mkdir(parents=True)
    (folder / "f").write_text("12345")
    assert cli.main(["remove", "-y", "--delete-data", "org.gnome.Calculator"]) == 0
    assert "Deleted its saved data (5 bytes)" in capsys.readouterr().out
    assert not Path(folder).exists()


@pytest.mark.parametrize(
    "text", ["[]", '"hello"', "null", '{"apps": {"a": 1}}', '{"apps": [1, "x"]}']
)
def test_odd_json_files_never_crash(isolated_xdg, text):
    """A hand-edited registry or settings file that is valid JSON but the wrong shape."""
    from porch.core.config import Settings, load_settings, settings_file

    reg = Registry()
    reg.path.parent.mkdir(parents=True, exist_ok=True)
    reg.path.write_text(text)
    assert reg.entries() == []
    settings_file().parent.mkdir(parents=True, exist_ok=True)
    settings_file().write_text(text)
    assert load_settings() == Settings()


def test_settings_with_wrong_types_fall_back(isolated_xdg):
    from porch.core.config import load_settings, settings_file

    settings_file().parent.mkdir(parents=True, exist_ok=True)
    settings_file().write_text('{"appimage_folder": 5, "install_scope": ["x"]}')
    settings = load_settings()
    assert settings.install_scope == "user"
    assert settings.appimage_path == Path.home() / "Applications"


def test_deb_packages_are_listed_as_system_wide(isolated_xdg):
    Registry().add(RegistryEntry("example-tool", "deb", "Example tool", "1.0"))
    Registry().add(RegistryEntry("org.example.Notes", "appimage", "Notes", "1.0"))
    scopes = {a.app_id: a.scope_label for a in list_installed(include_flatpak=False)}
    assert scopes == {"example-tool": "for everyone", "org.example.Notes": "just for you"}


def test_app_id_with_a_line_break_is_refused(isolated_xdg):
    with pytest.raises(PorchError):
        app_data_dir("org.example.App\n")


def test_deb_packages_are_named_by_package_not_summary(isolated_xdg):
    from porch.core.packagekit import DebInstaller

    class Pkg:
        package, version, architecture = "google-chrome-stable", "1.0", "amd64"
        summary, installed_size, path = "The web browser from Google", 5, "/tmp/chrome.deb"

    class Client:
        def install_file(self, path, progress, cancellable):
            pass

    assert DebInstaller(client=Client()).install(Pkg()).name == "google-chrome-stable"
    # an entry written the old way (summary as the name) is listed the new way too
    Registry().add(
        RegistryEntry("example-tool", "deb", "A handy example tool", path="example-tool")
    )
    apps = {a.app_id: a for a in list_installed(include_flatpak=False)}
    assert apps["google-chrome-stable"].name == "google-chrome-stable"
    assert apps["example-tool"].name == "example-tool"
    assert apps["example-tool"].summary == "A handy example tool"
    assert [a.app_id for a in filter_apps(list(apps.values()), "web browser")] == [
        "google-chrome-stable"
    ]


def test_unknown_appearance_falls_back_to_system(isolated_xdg):
    import json

    from porch.core.config import load_settings, settings_file

    settings_file().parent.mkdir(parents=True, exist_ok=True)
    settings_file().write_text(json.dumps({"appearance": "purple"}))
    assert load_settings().appearance == "system"
