# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

from tests.gui.conftest import pump, wait_for

from porch.core.inspect import inspect_file
from porch.gui import window as window_mod
from porch.gui.window import InstallWindow


def exe(tmp_path, name):
    path = Path(tmp_path) / name
    path.write_bytes(b"MZ\x90\0" + b"\0" * 300)
    return inspect_file(path)


def test_native_version_offered(tmp_path, monkeypatch):
    opened = []
    win = InstallWindow(None, report=exe(tmp_path, "SpotifySetup.exe"), bottles_check=lambda: False)
    monkeypatch.setattr(win, "open_flathub_app", lambda app: opened.append(app.flathub))
    win.windows_view.on_install = win.open_flathub_app
    win.present()
    assert win.root_stack.get_visible_child_name() == "windows"
    assert win.windows_view.native_group.get_visible()
    assert wait_for(lambda: "installs Bottles first" in win.windows_view.setup_row.get_subtitle())
    assert not win.windows_view.setup_button.has_css_class("suggested-action")
    rows = win.windows_view.rows()
    assert rows[0].get_title() == "Spotify"
    rows[0].install_button.emit("clicked")
    assert opened == ["com.spotify.Client"]
    win.close()


def test_alternatives_and_bottles(tmp_path):
    win = InstallWindow(None, report=exe(tmp_path, "OfficeSetup.exe"), bottles_check=lambda: True)
    win.present()
    pump()
    assert not win.windows_view.native_group.get_visible()
    assert win.windows_view.setup_button.get_visible()
    pump(0.2)
    assert "installs Bottles first" not in win.windows_view.setup_row.get_subtitle()
    names = [r.get_title() for r in win.windows_view.rows()]
    assert names == ["LibreOffice", "ONLYOFFICE"]  # not duplicated after the 2nd show()
    win.close()


def test_unknown_program(tmp_path):
    win = InstallWindow(None, report=exe(tmp_path, "mystery-tool.exe"), bottles_check=lambda: False)
    assert "doesn't know a Linux version" in win.windows_view.intro.get_label()
    assert win.windows_view.setup_button.has_css_class("suggested-action")
    win.close()


class FakeBottlesInstaller:
    def __init__(self, launchers):
        self.launchers = launchers
        self.installed_programs = []
        self.launched = []

    def install(self, program, progress=None, cancellable=None):
        from porch.core.registry import RegistryEntry

        self.installed_programs.append(program.name)
        progress(0.5, f"Running the {program.name} installer")
        return RegistryEntry(
            "windows.Tool",
            "windows",
            program.name,
            path="Tool",
            extra={
                "launchers": [{"name": n, "target": "x", "desktop": ""} for n in self.launchers]
            },
        )

    def rescan(self, app_id):
        self.launchers = ["Mystery Tool"]
        return self.install(type("P", (), {"name": "mystery-tool"})(), lambda *a: None)

    def launch(self, app_id):
        self.launched.append(app_id)


def test_set_up_with_bottles(tmp_path):
    bottles = FakeBottlesInstaller(["Mystery Tool"])
    win = InstallWindow(
        None,
        report=exe(tmp_path, "mystery-tool.exe"),
        bottles_check=lambda: True,
        windows_installer=bottles,
        launcher=lambda app_id: None,
    )
    win.present()
    win.windows_view.setup_button.emit("clicked")
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert bottles.installed_programs == ["mystery-tool"]
    assert win.finished.status_page.get_title() == "mystery-tool is ready"
    assert "Mystery Tool" in win.finished.status_page.get_description()
    win.close()


def test_installer_found_nothing_then_check_again(tmp_path):
    bottles = FakeBottlesInstaller([])
    win = InstallWindow(
        None,
        report=exe(tmp_path, "mystery-tool.exe"),
        bottles_check=lambda: True,
        windows_installer=bottles,
    )
    win.present()
    win.windows_view.setup_button.emit("clicked")
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert win.finished.launch_button.get_label() == "_Check Again"
    win.finished.launch_button.emit("clicked")
    assert wait_for(lambda: win.finished.launch_button.get_label() == "_Launch now")
    win.close()


def test_game_launcher_goes_to_lutris(tmp_path):
    started = []
    win = InstallWindow(
        None,
        report=exe(tmp_path, "EpicInstaller-15.17.1.msi"),
        bottles_check=lambda: True,
        lutris_starter=started.append,
    )
    win.present()
    assert wait_for(lambda: "Lutris" in win.windows_view.setup_row.get_title())
    win.windows_view.setup_button.emit("clicked")
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert [g.slug for g in started] == ["epic-games-store"]
    assert "Lutris is setting up" in win.finished.status_page.get_title()
    assert not win.finished.launch_button.get_visible()
    win.close()


def test_url_loading(tmp_path, monkeypatch):
    from conftest import FIXTURES

    ref = FIXTURES / "flatpakref" / "org.videolan.VLC.flatpakref"
    monkeypatch.setattr(window_mod, "fetch_flatpakref", lambda url: ref)
    seen = []
    win = InstallWindow(
        None,
        url="https://dl.flathub.org/repo/appstream/org.videolan.VLC.flatpakref",
        inspector=lambda p: (
            seen.append(p)
            or __import__("porch.core.inspect", fromlist=["x"]).inspect_file(p, online=False)
        ),
        online_check=lambda u: True,
        estimator=lambda r, i: None,
        check_existing=False,
    )
    assert wait_for(lambda: seen == [str(ref)])
    win.close()
