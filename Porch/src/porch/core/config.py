# SPDX-License-Identifier: GPL-3.0-or-later
"""Porch's settings, stored as JSON in ``~/.config/porch/settings.json``."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from porch.core.log import get_logger
from porch.core.paths import config_dir

log = get_logger("config")

SCOPES = ("user", "system")
APPEARANCES = ("system", "light", "dark")


@dataclass
class Settings:
    install_scope: str = "user"  # "user" (just me) or "system" (everyone)
    appimage_folder: str = ""  # empty = ~/Applications
    show_advanced: bool = False  # technical details (permission keys, ref names…)
    appearance: str = "system"  # "system" (follow the desktop), "light" or "dark"

    @property
    def appimage_path(self) -> Path:
        return (
            Path(self.appimage_folder).expanduser()
            if self.appimage_folder
            else Path.home() / "Applications"
        )


def settings_file() -> Path:
    return config_dir() / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_file()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as exc:
        log.warning("settings unreadable (%s); using defaults", exc)
        return Settings()
    if not isinstance(raw, dict):
        log.warning("settings file isn't a JSON object; using defaults")
        return Settings()
    known = {f.name for f in fields(Settings)}
    settings = Settings(**{k: v for k, v in raw.items() if k in known})
    if settings.install_scope not in SCOPES:
        settings.install_scope = "user"
    if not isinstance(settings.appimage_folder, str):
        settings.appimage_folder = ""
    settings.show_advanced = bool(settings.show_advanced)
    if settings.appearance not in APPEARANCES:
        settings.appearance = "system"
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".settings-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(settings), fh, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
