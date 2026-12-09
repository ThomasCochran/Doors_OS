# SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop shortcuts ("Add to desktop")."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def desktop_folder() -> Path:
    """The user's Desktop folder (honours ``xdg-user-dirs``)."""
    override = os.environ.get("PORCH_DESKTOP_DIR")
    if override:
        return Path(override)
    try:
        out = subprocess.run(
            ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5, check=False
        ).stdout.strip()
        if out:
            return Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / "Desktop"


def add_desktop_shortcut(desktop_file: Path, folder: Path | None = None) -> Path:
    """Copy an app's .desktop file to the Desktop and mark it trusted."""
    folder = folder or desktop_folder()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / desktop_file.name
    shutil.copyfile(desktop_file, target)
    target.chmod(0o755)
    _mark_trusted(target)
    return target


def remove_desktop_shortcut(file_name: str, marker: str, folder: Path | None = None) -> bool:
    """Delete a Desktop shortcut Porch made when installing, if it's still there.

    Only a file containing the line ``marker`` (e.g. ``X-Flatpak=<app id>``) is
    removed, so a launcher the person made themselves is never touched.
    """
    target = (folder or desktop_folder()) / file_name
    try:
        if target.is_symlink() or marker not in target.read_text(errors="replace").splitlines():
            return False
        target.unlink()
    except OSError:
        return False
    return True


def _mark_trusted(path: Path) -> None:
    """GNOME Files and Nemo only run desktop launchers marked as trusted."""
    try:
        from gi.repository import Gio

        Gio.File.new_for_path(str(path)).set_attribute_string(
            "metadata::trusted", "true", Gio.FileQueryInfoFlags.NONE, None
        )
    except Exception:  # noqa: BLE001 - best effort; not every file manager supports it
        pass
