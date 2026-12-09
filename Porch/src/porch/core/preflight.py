# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks before installing: internet, disk space, existing installs, Flathub."""

from __future__ import annotations

import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from porch.core.errors import PorchError, from_glib
from porch.core.flatpakref import is_flathub_url
from porch.core.log import get_logger
from porch.core.units import format_size
from porch.core.versions import compare_versions

log = get_logger("preflight")

FLATHUB_REPO_URL = "https://dl.flathub.org/repo/"
FLATHUB_REPO_FILE = "https://dl.flathub.org/repo/flathub.flatpakrepo"
SAFETY_MARGIN = 200 * 1000 * 1000  # leave room for unpacking and the rest of the system


class OfflineError(PorchError):
    """No internet connection."""


class NotEnoughSpaceError(PorchError):
    """The disk is too full."""


def is_online(url: str = FLATHUB_REPO_URL, timeout: float = 6.0) -> bool:
    """Can we actually reach ``url``? (A HEAD request; any HTTP answer counts.)

    Only a real request decides. GLib's NetworkMonitor is not asked first: in VMs and
    on networks NetworkManager doesn't manage it often says "no network" while the
    internet works fine, which made Porch refuse to install anything.
    """
    if not url:
        url = FLATHUB_REPO_URL  # nothing to check against: ask Flathub instead
    try:
        request = urllib.request.Request(url, method="HEAD")
    except ValueError as exc:  # not a web address at all
        log.info("offline check skipped for %r: %s", url, exc)
        return True
    try:
        with urllib.request.urlopen(request, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True  # the server answered, so we're online
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.info("offline check failed for %s: %s", url, exc)
        return False


def require_online(url: str = FLATHUB_REPO_URL, online=None) -> None:
    if not (online or is_online)(url):
        raise OfflineError(
            "You're not connected to the internet.",
            f"Couldn't reach {url}. Connect to the internet and press Try Again.",
        )


def existing_folder(path: Path) -> Path:
    """The path itself, or its nearest parent that exists (for disk_usage)."""
    path = Path(path)
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def free_space(path: Path) -> int:
    return shutil.disk_usage(existing_folder(path)).free


def check_disk_space(needed: int, path: Path, free=None) -> None:
    """Raise :class:`NotEnoughSpaceError` if ``needed`` bytes won't fit at ``path``."""
    available = (free or free_space)(path)
    log.debug("disk check: need %s (+margin) at %s, %s free", needed, path, available)
    if needed + SAFETY_MARGIN > available:
        short = needed + SAFETY_MARGIN - available
        raise NotEnoughSpaceError(
            "There isn't enough free disk space to install this app.",
            f"Needs about {format_size(needed)}, but only {format_size(available)} is free "
            f"at {existing_folder(path)}. Free up at least {format_size(short)} and try again.",
        )


class InstallStatus(StrEnum):
    """How the file being opened relates to what's already installed."""

    NOT_INSTALLED = "not-installed"
    UP_TO_DATE = "up-to-date"
    UPDATE_AVAILABLE = "update-available"
    OLDER_FILE = "older-file"  # the installed copy is newer than the file
    UNKNOWN = "unknown"  # installed, but Porch couldn't check for updates


@dataclass(frozen=True)
class ExistingInstall:
    status: InstallStatus
    installed_version: str = ""
    file_version: str = ""


def classify_existing(state, file_version: str = "", is_bundle: bool = False) -> ExistingInstall:
    """Decide what to offer when the app is already installed.

    ``state`` is an :class:`porch.core.installer.InstallState`.
    """
    if not state.installed:
        return ExistingInstall(InstallStatus.NOT_INSTALLED, file_version=file_version)
    installed = state.version
    if is_bundle and file_version and installed:
        cmp = compare_versions(file_version, installed)
        if cmp < 0:
            status = InstallStatus.OLDER_FILE
        elif cmp > 0:
            status = InstallStatus.UPDATE_AVAILABLE
        else:
            status = InstallStatus.UP_TO_DATE
    elif state.update_available:
        status = InstallStatus.UPDATE_AVAILABLE
    elif state.update_available is False:
        status = InstallStatus.UP_TO_DATE
    else:
        status = InstallStatus.UNKNOWN
    return ExistingInstall(status, installed, file_version)


def flathub_configured(installer) -> bool:
    """Is there a remote pointing at Flathub that ``installer`` can use?"""
    try:
        remotes = installer.installation.list_remotes(None)
    except Exception:  # noqa: BLE001 - PorchError, GLib.Error: either way, not usable
        return False
    return any(is_flathub_url(r.get_url() or "") and not r.get_disabled() for r in remotes)


def add_flathub(installer, fetch=None) -> None:
    """Add Flathub to ``installer``'s installation (after the user agreed)."""
    from porch.core.appstream import http_get
    from porch.core.flatpak_backend import load_flatpak

    Flatpak, GLib, _ = load_flatpak()
    data = (fetch or http_get)(FLATHUB_REPO_FILE)
    try:
        remote = Flatpak.Remote.new_from_file("flathub", GLib.Bytes.new(data))
        installer.installation.add_remote(remote, True, None)
    except GLib.Error as exc:
        raise from_glib(exc) from exc
    log.info("added the flathub remote to %s", installer.label)
