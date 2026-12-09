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
    assert wait_for(lambda: win.windows_view.get_bottles_button.get_visible())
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
    assert wait_for(lambda: win.windows_view.bottles_button.get_visible())
    names = [r.get_title() for r in win.windows_view.rows()]
    assert names == ["LibreOffice", "ONLYOFFICE"]  # not duplicated after the 2nd show()
    win.close()


def test_unknown_program(tmp_path):
    win = InstallWindow(None, report=exe(tmp_path, "mystery-tool.exe"), bottles_check=lambda: False)
    assert "doesn't know a Linux version" in win.windows_view.intro.get_label()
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
