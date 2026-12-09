# SPDX-License-Identifier: GPL-3.0-or-later
"""Single-file Flatpak bundles (``.flatpak``).

Unlike a ``.flatpakref``, a bundle contains the app itself, so Porch can read
its name, permissions, description and icon without the internet.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from porch.core.errors import BadFileError
from porch.core.flatpak_backend import load_flatpak

# The bundle file is one serialized GVariant (an OSTree static-delta superblock).
SUPERBLOCK_TYPE = "(a{sv}tayay(a(ayay))aya(uayttay)a(yaytt))"


@dataclass(frozen=True)
class FlatpakBundle:
    path: str
    name: str
    branch: str
    arch: str
    is_runtime: bool
    origin: str = ""  # repository URL the bundle says it came from (not verified)
    runtime_repo: str = ""  # .flatpakrepo URL for the runtime it needs
    installed_size: int = 0
    signed: bool = False  # True when the bundle carries GPG keys to verify itself
    metadata: bytes = b""
    appstream: bytes = b""
    icon: bytes = b""

    is_bundle = True
    is_appimage = False
    is_deb = False
    is_windows = False
    raw = b""
    title = ""
    homepage = ""
    gpg_key = ""
    collection_id = ""
    suggest_remote_name = ""

    @property
    def kind(self) -> str:
        return "runtime" if self.is_runtime else "app"

    @property
    def ref_string(self) -> str:
        return f"{self.kind}/{self.name}/{self.arch}/{self.branch}"

    @property
    def url(self) -> str:
        return self.origin

    @property
    def is_flathub(self) -> bool:
        # A bundle can *claim* any origin; it isn't proof it came from Flathub.
        return False

    @property
    def remote_name(self) -> str:
        return ""

    @property
    def source_label(self) -> str:
        host = urlparse(self.origin).hostname if self.origin else ""
        label = f"the file {Path(self.path).name}"
        return f"{label} (says it's from {host})" if host else label


def bundle_has_gpg_keys(data) -> bool:
    """Look inside the bundle header for embedded GPG keys.

    ``data`` is the bundle's contents: ``bytes``, or a ``GLib.Bytes`` (e.g. of a
    memory-mapped file, so a large bundle isn't loaded into memory).
    """
    _, GLib, _ = load_flatpak()
    try:
        if isinstance(data, bytes | bytearray):
            data = GLib.Bytes.new(data)
        variant = GLib.Variant.new_from_bytes(GLib.VariantType.new(SUPERBLOCK_TYPE), data, False)
        header = variant.get_child_value(0)
        keys = header.lookup_value("gpg-keys", None)
        return keys is not None and keys.get_size() > 0
    except (TypeError, ValueError, GLib.Error):
        return False


def load_bundle(path: str | os.PathLike) -> FlatpakBundle:
    Flatpak, GLib, Gio = load_flatpak()
    path = Path(path)
    if not path.is_file():
        raise BadFileError(f"Porch can't find the file “{path.name}”.", str(path))
    try:
        bref = Flatpak.BundleRef.new(Gio.File.new_for_path(str(path)))
    except GLib.Error as exc:
        raise BadFileError(
            "This app file is damaged or isn't a Flatpak bundle.", str(exc.message)
        ) from exc

    def data_of(getter) -> bytes:
        value = getter()
        return bytes(value.get_data()) if value is not None else b""

    icon = b""
    for size in (128, 64):
        icon = data_of(lambda s=size: bref.get_icon(s))
        if icon:
            break
    try:
        # Bundles hold the whole app (often hundreds of megabytes): map, don't read.
        signed = bundle_has_gpg_keys(GLib.MappedFile.new(str(path), False).get_bytes())
    except GLib.Error:
        signed = False
    return FlatpakBundle(
        path=str(path),
        name=bref.get_name(),
        branch=bref.get_branch() or "master",
        arch=bref.get_arch(),
        is_runtime=bref.get_kind() == Flatpak.RefKind.RUNTIME,
        origin=bref.get_origin() or "",
        runtime_repo=bref.get_runtime_repo_url() or "",
        installed_size=bref.get_installed_size(),
        signed=signed,
        metadata=data_of(bref.get_metadata),
        appstream=data_of(bref.get_appstream),
        icon=icon,
    )
