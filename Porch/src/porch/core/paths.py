# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Porch keeps its own files (always under the XDG base directories)."""

from __future__ import annotations

import os
from pathlib import Path


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value and os.path.isabs(value) else Path.home() / fallback
    return base / "porch"


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def peek_installation_dir() -> Path:
    """A private, throw-away Flatpak installation used only to *read* app details.

    Adding a temporary remote here lets us look at an app's metadata and
    permissions before the user agrees to anything, without changing the
    system's real Flatpak configuration.
    """
    override = os.environ.get("PORCH_PEEK_DIR")
    return Path(override) if override else cache_dir() / "peek-installation"
