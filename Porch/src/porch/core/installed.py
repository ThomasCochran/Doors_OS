# SPDX-License-Identifier: GPL-3.0-or-later
"""Porch's "Add or Remove Programs": what's installed, and cleaning up after it."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from porch.core.errors import PorchError
from porch.core.installer import SYSTEM, USER, FlatpakInstaller
from porch.core.log import get_logger
from porch.core.registry import Registry

log = get_logger("installed")

APP_ID_RE = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+$")
ICON_SIZES = ("128x128", "256x256", "512x512", "64x64", "96x96", "48x48")
SCOPE_LABELS = {
    USER: "just for you",
    SYSTEM: "for everyone",
    "path": "in a custom folder",
}
KIND_LABELS = {
    "flatpak": "Flatpak",
    "appimage": "AppImage",
    "deb": "Debian package",
    "windows": "Windows program (Bottles)",
}


@dataclass
class InstalledApp:
    app_id: str
    name: str
    kind: str = "flatpak"  # "flatpak", "appimage", "deb", "windows"
    version: str = ""
    branch: str = ""
    summary: str = ""
    installed_size: int = 0
    scope: str = USER
    origin: str = ""
    icon_path: str = ""

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)

    @property
    def scope_label(self) -> str:
        return SCOPE_LABELS.get(self.scope, self.scope)


def find_icon(deploy_dir: str, app_id: str) -> str:
    base = Path(deploy_dir) / "export" / "share" / "icons" / "hicolor"
    for size in ICON_SIZES:
        candidate = base / size / "apps" / f"{app_id}.png"
        if candidate.exists():
            return str(candidate)
    svg = base / "scalable" / "apps" / f"{app_id}.svg"
    return str(svg) if svg.exists() else ""


def app_from_ref(ref, scope: str) -> InstalledApp:
    deploy = ref.get_deploy_dir() or ""
    return InstalledApp(
        app_id=ref.get_name(),
        name=ref.get_appdata_name() or ref.get_name(),
        version=ref.get_appdata_version() or "",
        branch=ref.get_branch(),
        summary=ref.get_appdata_summary() or "",
        installed_size=ref.get_installed_size(),
        scope=scope,
        origin=ref.get_origin() or "",
        icon_path=find_icon(deploy, ref.get_name()) if deploy else "",
    )


def default_installers() -> list[FlatpakInstaller]:
    if os.environ.get("PORCH_INSTALLATION"):
        return [FlatpakInstaller()]
    return [FlatpakInstaller(USER), FlatpakInstaller(SYSTEM)]


def list_flatpak_apps(installers: list[FlatpakInstaller] | None = None) -> list[InstalledApp]:
    from porch.core.flatpak_backend import load_flatpak

    Flatpak, GLib, _ = load_flatpak()
    apps = []
    for installer in installers or default_installers():
        try:
            refs = installer.installation.list_installed_refs_by_kind(Flatpak.RefKind.APP, None)
        except (GLib.Error, PorchError) as exc:
            log.info("can't list %s: %s", installer.label, exc)
            continue
        apps.extend(app_from_ref(ref, installer.scope_key) for ref in refs)
    return apps


def _registry_app(e) -> InstalledApp:
    name, summary = e.name, str(e.extra.get("summary") or "")
    if e.kind == "deb" and e.path and name != e.path:
        # Entries written before 1.0 used the package's one-line summary as its name
        # ("web browser from Google"). Show the package name; keep the summary for search.
        name, summary = e.path, summary or e.name
    return InstalledApp(
        app_id=e.app_id,
        name=name,
        kind=e.kind,
        version=e.version,
        summary=summary,
        installed_size=e.installed_size,
        icon_path=e.icon,
        origin=e.path,
        scope=SYSTEM if e.kind == "deb" else USER,
    )


def list_registry_apps(registry: Registry | None = None) -> list[InstalledApp]:
    apps = [_registry_app(e) for e in (registry or Registry()).entries()]
    return sorted(apps, key=lambda a: a.name.lower())


def list_installed(
    installers=None, registry: Registry | None = None, include_flatpak: bool = True
) -> list[InstalledApp]:
    apps = list_flatpak_apps(installers) if include_flatpak else []
    apps += list_registry_apps(registry)
    return sorted(apps, key=lambda a: (a.name.lower(), a.app_id))


def filter_apps(apps: list[InstalledApp], query: str) -> list[InstalledApp]:
    words = query.lower().split()
    if not words:
        return list(apps)

    def haystack(app: InstalledApp) -> str:
        return f"{app.name} {app.app_id} {app.summary} {app.kind_label}".lower()

    return [a for a in apps if all(w in haystack(a) for w in words)]


# --- saved data (~/.var/app/<id>) ---------------------------------------------


def app_data_dir(app_id: str) -> Path:
    if not APP_ID_RE.fullmatch(app_id):
        raise PorchError("That isn't a valid app ID.", repr(app_id))
    return Path.home() / ".var" / "app" / app_id


def folder_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def app_data_size(app_id: str) -> int:
    path = app_data_dir(app_id)
    return folder_size(path) if path.is_dir() else 0


def delete_app_data(app_id: str) -> int:
    """Delete ``~/.var/app/<app_id>``. Returns the bytes freed.

    Refuses anything that isn't a real folder directly inside ``~/.var/app``.
    """
    path = app_data_dir(app_id)
    if not path.exists():
        return 0
    base = (Path.home() / ".var" / "app").resolve()
    if path.is_symlink() or path.resolve().parent != base:
        raise PorchError(
            "Porch won't delete that folder because it isn't where it expects.", str(path)
        )
    size = folder_size(path)
    shutil.rmtree(path)
    log.info("deleted saved data for %s (%d bytes)", app_id, size)
    return size


# --- unused runtimes ------------------------------------------------------------


@dataclass(frozen=True)
class UnusedRuntime:
    ref: str
    installed_size: int

    @property
    def name(self) -> str:
        return self.ref.split("/")[1]


def find_unused_runtimes(installer: FlatpakInstaller) -> list[UnusedRuntime]:
    from porch.core.flatpak_backend import load_flatpak

    _, GLib, _ = load_flatpak()
    try:
        refs = installer.installation.list_unused_refs(None, None)
    except GLib.Error as exc:
        log.info("can't list unused refs: %s", exc)
        return []
    return [UnusedRuntime(r.format_ref(), r.get_installed_size()) for r in refs]
