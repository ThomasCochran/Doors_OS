# SPDX-License-Identifier: GPL-3.0-or-later
"""Make Porch open app files when they're double-clicked.

Installs Porch's ``.desktop`` file for the current user and registers it as
the default handler for the file types Porch understands (``xdg-mime default``).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

from porch import APP_ID
from porch.core.errors import PorchError

DESKTOP_FILE = f"{APP_ID}.desktop"


DEB_MIME = "application/vnd.debian.binary-package"


def handled_mime_types(debian: bool | None = None) -> list[str]:
    from porch.core.deb import is_debian_family

    types: list[str] = []
    for line in desktop_template().splitlines():
        if line.startswith("MimeType="):
            types = [m for m in line.split("=", 1)[1].split(";") if m]
    if debian if debian is not None else is_debian_family():
        types.append(DEB_MIME)  # .deb support is hidden on other distributions
    return types


def desktop_template() -> str:
    return resources.files("porch").joinpath("data", DESKTOP_FILE).read_text()


def applications_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "applications"


def _running_from_source() -> bool:
    return shutil.which("porch") is None


def exec_line() -> str:
    """How the file manager should start Porch."""
    if not _running_from_source():
        return "porch %U"
    src = Path(__file__).resolve().parents[2]  # …/src
    return f"env PYTHONPATH={src} {sys.executable} -m porch %U"


def desktop_entry() -> str:
    lines = []
    for line in desktop_template().splitlines():
        if line.startswith("Exec="):
            line = f"Exec={exec_line()}"
        elif line.startswith("MimeType="):
            line = "MimeType=" + "".join(f"{m};" for m in handled_mime_types())
        lines.append(line)
    return "\n".join(lines) + "\n"


def _run(cmd: list[str]) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def icons_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "icons" / "hicolor"


ICONS = {f"{APP_ID}.svg": "scalable", f"{APP_ID}-symbolic.svg": "symbolic"}


def install_icons() -> list[Path]:
    installed = []
    for name, size in ICONS.items():
        target = icons_dir() / size / "apps" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(resources.files("porch").joinpath("data", "icons", name).read_bytes())
        installed.append(target)
    return installed


def install_desktop_integration(make_default: bool = True) -> list[str]:
    """Install the launcher and (optionally) make Porch the default. Returns a log."""
    log = [f"Installed icon {path}" for path in install_icons()]
    folder = applications_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / DESKTOP_FILE
    target.write_text(desktop_entry())
    log.append(f"Installed {target}")
    if _run(["update-desktop-database", str(folder)]):
        log.append("Updated the desktop database")
    if make_default:
        if not _run(["xdg-mime", "default", DESKTOP_FILE, *handled_mime_types()]):
            raise PorchError(
                (
                    "Porch was added to the app menu, but couldn't be made the default for "
                    "app files."
                ),
                "xdg-mime is missing or failed (install xdg-utils).",
            )
        log.append(f"Porch now opens: {', '.join(handled_mime_types())}")
    return log


def remove_desktop_integration() -> list[str]:
    for name, size in ICONS.items():
        (icons_dir() / size / "apps" / name).unlink(missing_ok=True)
    target = applications_dir() / DESKTOP_FILE
    if target.exists():
        target.unlink()
        _run(["update-desktop-database", str(applications_dir())])
        return [f"Removed {target}"]
    return ["Porch's launcher wasn't installed."]


def current_default(mime_type: str) -> str:
    try:
        out = subprocess.run(
            ["xdg-mime", "query", "default", mime_type],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip()
