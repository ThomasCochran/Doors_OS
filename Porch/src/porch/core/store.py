# SPDX-License-Identifier: GPL-3.0-or-later
"""Find apps on Flathub by name, for Porch's "Find Apps" tab and ``porch search``.

Installing a result goes through the normal install wizard, using the app's
``.flatpakref`` on Flathub, so it gets the same permissions page and checks as a
downloaded app file.
"""

from __future__ import annotations

import platform
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass

from porch.core.appstream import flathub_search
from porch.core.download import flathub_ref_url
from porch.core.errors import MetadataUnavailableError
from porch.core.preflight import OfflineError

# Flathub's search also finds things that aren't apps you open (add-ons, fonts…).
APP_TYPES = ("desktop-application", "desktop")

# platform.machine() → Flatpak's name for the same processor type
FLATPAK_ARCHES = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}


@dataclass(frozen=True)
class StoreApp:
    app_id: str
    name: str
    summary: str = ""
    developer: str = ""
    icon_url: str = ""
    verified: bool = False

    @property
    def ref_url(self) -> str:
        """The app's ``.flatpakref`` on Flathub: what the install wizard opens."""
        return flathub_ref_url(self.app_id)


def this_arch() -> str:
    machine = platform.machine().lower()
    return FLATPAK_ARCHES.get(machine, machine)


def _app_from_hit(hit: dict) -> StoreApp | None:
    app_id = hit.get("app_id") or ""
    if not app_id or not isinstance(app_id, str):
        return None
    return StoreApp(
        app_id=app_id,
        name=hit.get("name") or app_id,
        summary=hit.get("summary") or "",
        developer=hit.get("developer_name") or "",
        icon_url=hit.get("icon") or "",
        verified=bool(hit.get("verification_verified")),
    )


def search_apps(
    query: str,
    search: Callable[[str], list[dict]] = flathub_search,
    arch: str | None = None,
    limit: int = 50,
) -> list[StoreApp]:
    """Apps on Flathub matching ``query``, best match first.

    Only apps that open in a window and run on this computer. Raises
    :class:`OfflineError` when Flathub can't be reached at all.
    """
    query = " ".join(query.split())
    if not query:
        return []
    try:
        hits = search(query)
    except MetadataUnavailableError as exc:
        cause = exc.__cause__
        if isinstance(cause, (urllib.error.URLError, TimeoutError, OSError)) and not isinstance(
            cause, urllib.error.HTTPError
        ):
            raise OfflineError(
                "You're not connected to the internet.",
                f"Porch couldn't reach Flathub to search for apps: {exc.details}",
            ) from exc
        raise
    arch = arch or this_arch()
    apps: list[StoreApp] = []
    seen: set[str] = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        if hit.get("type") and hit["type"] not in APP_TYPES:
            continue
        arches = hit.get("arches")
        if arches and arch not in arches:
            continue
        app = _app_from_hit(hit)
        if app is None or app.app_id in seen:
            continue
        seen.add(app.app_id)
        apps.append(app)
        if len(apps) >= limit:
            break
    return apps
