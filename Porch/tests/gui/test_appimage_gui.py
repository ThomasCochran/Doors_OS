# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

from tests.gui.conftest import pump, wait_for

from porch.core.appimage import AppImageInstaller
from porch.core.inspect import inspect_file
from porch.gui import window as window_mod
from porch.gui.window import InstallWindow
from squashfs_writer import fake_appimage

DESKTOP = b"[Desktop Entry]\nType=Application\nName=Notes\nExec=notes %U\nIcon=notes\n"


def make(tmp_path, marker=b"fusermount3"):
    path = tmp_path / "Notes.AppImage"
    path.write_bytes(fake_appimage({"notes.desktop": DESKTOP, "notes.png": b"\x89PNG"}, marker))
    return inspect_file(path)


def test_appimage_flow_installs_and_skips_permissions(tmp_path, isolated_xdg):
    report = make(tmp_path)
    appimages = AppImageInstaller(folder=tmp_path / "Applications")
    win = InstallWindow(None, report=report, appimage_installer=appimages)
    win.present()
    pump()
    pages = win.wizard.pages
    assert win.appimage_warning in pages and win.permissions not in pages
    win.wizard.next()
    assert win.wizard.current is win.appimage_warning
    win.wizard.next()
    assert win.wizard.current is win.appimage_warning  # must tick "I understand"
    win.appimage_warning.check.set_active(True)
    win.wizard.next()
    assert win.wizard.current is win.summary
    assert win.summary.download_row.get_subtitle() == "Nothing to download"
    win.wizard.next()
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert (tmp_path / "Applications" / "Notes.AppImage").exists()
    win.close()


def test_missing_fuse_page(tmp_path, isolated_xdg, monkeypatch):
    monkeypatch.setattr(
        window_mod,
        "fuse_status",
        lambda info: __import__("porch.core.appimage", fromlist=["x"]).FuseStatus(
            False, "needs FUSE 2", "sudo apt install libfuse2t64"
        ),
    )
    report = make(tmp_path, marker=b"libfuse.so.2")
    appimages = AppImageInstaller(folder=tmp_path / "Applications")
    win = InstallWindow(None, report=report, appimage_installer=appimages)
    assert win.fuse_page in win.wizard.pages
    assert win.fuse_page.fix_command.get_label() == "sudo apt install libfuse2t64"
    win.appimage_warning.check.set_active(True)
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: win.wizard.current is win.finished)
    entry = appimages.installed(report.app_id)
    assert "APPIMAGE_EXTRACT_AND_RUN=1" in Path(entry.desktop_file).read_text()
    win.close()


def test_already_installed_appimage(tmp_path, isolated_xdg):
    report = make(tmp_path)
    appimages = AppImageInstaller(folder=tmp_path / "Applications")
    appimages.install(report.ref)
    win = InstallWindow(None, report=report, appimage_installer=appimages)
    win.present()
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "installed")
    win.close()
