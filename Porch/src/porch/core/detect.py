# SPDX-License-Identifier: GPL-3.0-or-later
"""Work out what kind of app file we've been given."""

from __future__ import annotations

import os
from pathlib import Path

from porch.core.errors import BadFileError, reading

FLATPAKREF = "flatpakref"
FLATPAK_BUNDLE = "flatpak-bundle"
APPIMAGE = "appimage"
DEB = "deb"
WINDOWS = "windows"
UNKNOWN = "unknown"

MIME_TYPES = {
    FLATPAKREF: "application/vnd.flatpak.ref",
    FLATPAK_BUNDLE: "application/vnd.flatpak",
    APPIMAGE: "application/vnd.appimage",
    DEB: "application/vnd.debian.binary-package",
}


def detect(path: str | os.PathLike) -> str:
    path = Path(path)
    with reading(path), path.open("rb") as fh:
        head = fh.read(512)

    text = head.lstrip(b"\xef\xbb\xbf").lstrip()
    if text.startswith(b"[Flatpak Ref]") or b"\n[Flatpak Ref]" in head:
        return FLATPAKREF
    if head[:4] == b"\x7fELF" and head[8:11] in (b"AI\x01", b"AI\x02"):
        return APPIMAGE
    if head.startswith(b"!<arch>\n") and b"debian-binary" in head:
        return DEB
    suffix = path.suffix.lower()
    if suffix in (".exe", ".msi") or (head[:2] == b"MZ" and b"PE\0\0" in head):
        return WINDOWS
    if suffix == ".deb":
        return DEB
    if suffix == ".appimage":
        return APPIMAGE  # e.g. a truncated download; the reader explains
    if suffix == ".flatpakref":
        return FLATPAKREF  # let the parser explain what's wrong with it
    if suffix == ".flatpak":
        return FLATPAK_BUNDLE
    return UNKNOWN


def load_source(path: str | os.PathLike):
    """Read any supported app file.

    Returns a ``FlatpakRef``, ``FlatpakBundle``, ``AppImageInfo``, ``DebPackage`` or
    ``WindowsProgram``. They share ``is_bundle``/``is_appimage``/``is_deb``/
    ``is_windows`` flags, so callers can tell them apart.
    """
    kind = detect(path)
    if kind == FLATPAKREF:
        from porch.core.flatpakref import load_flatpakref

        return load_flatpakref(path)
    if kind == FLATPAK_BUNDLE:
        from porch.core.bundle import load_bundle

        return load_bundle(path)
    if kind == APPIMAGE:
        from porch.core.appimage import read_appimage

        return read_appimage(path)
    if kind == WINDOWS:
        from porch.core.windows import read_windows_file

        return read_windows_file(path)
    if kind == DEB:
        from porch.core.deb import is_debian_family, read_deb, system_name

        pkg = read_deb(path)
        if not is_debian_family():
            raise BadFileError(
                f"“{Path(path).name}” is a Debian package, and this computer runs "
                f"{system_name()}, which can't install those. Look for “{pkg.package}” on "
                "Flathub (flathub.org) instead.",
                "Porch only offers .deb support on Debian- and Ubuntu-based systems.",
            )
        return pkg
    raise BadFileError(
        f"Porch doesn't know how to install “{Path(path).name}”.",
        "Supported: .flatpakref links, .flatpak bundles, AppImages and (on Debian/Ubuntu) "
        ".deb packages.",
    )
