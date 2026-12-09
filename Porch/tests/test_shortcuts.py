# SPDX-License-Identifier: GPL-3.0-or-later
from porch.core.shortcuts import add_desktop_shortcut, remove_desktop_shortcut


def test_removes_only_shortcuts_porch_made(tmp_path):
    desktop = tmp_path / "Desktop"
    source = tmp_path / "org.gnome.Calculator.desktop"
    source.write_text("[Desktop Entry]\nName=Calculator\nX-Flatpak=org.gnome.Calculator\n")
    add_desktop_shortcut(source, desktop)
    mine = desktop / "notes.desktop"
    mine.parent.mkdir(exist_ok=True)
    mine.write_text("[Desktop Entry]\nName=My notes\n")

    assert not remove_desktop_shortcut("notes.desktop", "X-Flatpak=notes", desktop)
    assert mine.exists()
    assert not remove_desktop_shortcut("missing.desktop", "X-Flatpak=missing", desktop)
    assert remove_desktop_shortcut(
        "org.gnome.Calculator.desktop", "X-Flatpak=org.gnome.Calculator", desktop
    )
    assert not (desktop / "org.gnome.Calculator.desktop").exists()


def test_never_follows_a_symlink(tmp_path):
    target = tmp_path / "elsewhere.desktop"
    target.write_text("X-Flatpak=org.example.App\n")
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "Desktop" / "org.example.App.desktop").symlink_to(target)
    assert not remove_desktop_shortcut(
        "org.example.App.desktop", "X-Flatpak=org.example.App", tmp_path / "Desktop"
    )
    assert target.exists()
