# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch small app links (``.flatpakref``) from the web into Porch's cache."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from porch.core.appstream import http_get
from porch.core.errors import BadFileError
from porch.core.paths import cache_dir

MAX_REF_SIZE = 1024 * 1024


def flathub_ref_url(app_id: str) -> str:
    return f"https://dl.flathub.org/repo/appstream/{app_id}.flatpakref"


def is_web_link(text: str) -> bool:
    return urlparse(text).scheme in ("http", "https")


def fetch_flatpakref(url: str, fetch=http_get) -> Path:
    """Download a ``.flatpakref`` into ``~/.cache/porch/downloads`` and return its path."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.path.endswith(".flatpakref"):
        raise BadFileError("Porch can only open .flatpakref links from the web.", url)
    data = fetch(url)
    if len(data) > MAX_REF_SIZE or b"[Flatpak Ref]" not in data[:4096]:
        raise BadFileError("That link didn't lead to a Flatpak app link.", url)
    name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(parsed.path).name)
    folder = cache_dir() / "downloads"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_bytes(data)
    return target
