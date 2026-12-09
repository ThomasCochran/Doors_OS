# SPDX-License-Identifier: GPL-3.0-or-later
"""App details (description, developer, icon…) from AppStream data.

Two sources, in order of preference:

1. Flathub's public web API — quick and needs no local setup, but only knows
   Flathub apps.
2. The AppStream XML of any remote, downloaded into Porch's private "peek"
   installation (see :mod:`porch.core.flatpak_backend`).
"""

from __future__ import annotations

import gzip
import html
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from porch import __version__
from porch.core.errors import MetadataUnavailableError

FLATHUB_API = "https://flathub.org/api/v2"
USER_AGENT = f"Porch/{__version__} (+https://github.com/DarkTardigrade/porch)"

Fetcher = Callable[[str], bytes]


@dataclass
class AppDetails:
    app_id: str
    name: str = ""
    summary: str = ""
    description: str = ""
    developer: str = ""
    version: str = ""
    icon_url: str = ""
    homepage: str = ""
    license: str = ""
    verified: bool = False
    is_eol: bool = False
    extra: dict = field(default_factory=dict)


MAX_DOWNLOAD = 32 * 1024 * 1024  # app details, icons and app links are all far smaller


def http_get(url: str, timeout: float = 15.0, max_size: int = MAX_DOWNLOAD) -> bytes:
    """Fetch a web address. Only http(s): the address can come from an app's own
    metadata, and must never make Porch read ``file://`` or other local things."""
    if not url.lower().startswith(("https://", "http://")):
        raise MetadataUnavailableError("Porch can only download from web addresses.", url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(max_size + 1)
        if len(data) > max_size:
            raise MetadataUnavailableError("That download is unexpectedly large.", url)
        return data
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise MetadataUnavailableError(
                "This app wasn't found on Flathub.", f"{url}: HTTP 404"
            ) from exc
        raise MetadataUnavailableError(
            "Flathub didn't answer properly. Try again later.", f"{url}: HTTP {exc.code}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MetadataUnavailableError(
            "Porch couldn't reach the internet to look up this app.", f"{url}: {exc}"
        ) from exc


_TAG_RE = re.compile(r"<[^>]+>")


def html_to_text(markup: str) -> str:
    """Turn AppStream description markup (``<p>``, ``<li>``) into plain text."""
    if not markup:
        return ""
    text = re.sub(r"<li>\s*", "• ", markup)
    text = re.sub(r"</(p|li|ul|ol)>", "\n", text)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


class FlathubClient:
    """A tiny client for the parts of Flathub's API Porch needs."""

    def __init__(self, fetch: Fetcher = http_get, base: str = FLATHUB_API):
        self._fetch = fetch
        self._base = base

    def _json(self, path: str) -> dict:
        raw = self._fetch(f"{self._base}/{path}")
        try:
            data = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise MetadataUnavailableError(
                "Flathub sent back something Porch couldn't understand.", str(exc)
            ) from exc
        if not isinstance(data, dict):
            raise MetadataUnavailableError("This app wasn't found on Flathub.", path)
        return data

    def appstream(self, app_id: str) -> dict:
        return self._json(f"appstream/{app_id}")

    def summary(self, app_id: str) -> dict:
        return self._json(f"summary/{app_id}")

    def details(self, app_id: str) -> AppDetails:
        return details_from_flathub(app_id, self.appstream(app_id))


def details_from_flathub(app_id: str, data: dict) -> AppDetails:
    releases = data.get("releases") or []
    metadata = data.get("metadata") or {}
    urls = data.get("urls") or {}
    developer = data.get("developer_name") or ""
    if not developer and isinstance(data.get("developer"), dict):
        developer = data["developer"].get("name", "")
    return AppDetails(
        app_id=data.get("id") or app_id,
        name=data.get("name") or "",
        summary=data.get("summary") or "",
        description=html_to_text(data.get("description") or ""),
        developer=developer,
        version=(releases[0].get("version") or "") if releases else "",
        icon_url=data.get("icon") or "",
        homepage=urls.get("homepage", ""),
        license=data.get("project_license") or "",
        verified=bool(metadata.get("flathub::verification::verified")),
        is_eol=bool(data.get("is_eol")),
    )


# --- AppStream XML (any remote) ---------------------------------------------


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _untranslated(component: ET.Element, tag: str) -> ET.Element | None:
    lang_key = "{http://www.w3.org/XML/1998/namespace}lang"
    for child in component.findall(tag):
        if lang_key not in child.attrib:
            return child
    return component.find(tag)


def details_from_appstream_xml(data: bytes, app_id: str) -> AppDetails | None:
    """Find ``app_id`` in an AppStream catalog (optionally gzipped)."""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    root = ET.fromstring(data)
    for component in root.iter("component"):
        cid = _text(component.find("id"))
        if cid not in (app_id, f"{app_id}.desktop"):
            continue
        desc_el = _untranslated(component, "description")
        description = ""
        if desc_el is not None:
            description = html_to_text(
                "".join(ET.tostring(child, encoding="unicode") for child in desc_el)
            )
        developer = _text(component.find("developer/name")) or _text(
            _untranslated(component, "developer_name")
        )
        release = component.find("releases/release")
        icon = ""
        for icon_el in component.findall("icon"):
            if icon_el.get("type") == "remote":
                icon = _text(icon_el)
                break
        homepage = ""
        for url in component.findall("url"):
            if url.get("type") == "homepage":
                homepage = _text(url)
        return AppDetails(
            app_id=app_id,
            name=_text(_untranslated(component, "name")),
            summary=_text(_untranslated(component, "summary")),
            description=description,
            developer=developer,
            version=release.get("version", "") if release is not None else "",
            icon_url=icon,
            homepage=homepage,
            license=_text(component.find("project_license")),
        )
    return None


def load_appstream_file(path: Path, app_id: str) -> AppDetails | None:
    try:
        return details_from_appstream_xml(path.read_bytes(), app_id)
    except (OSError, ET.ParseError, EOFError):
        return None


def flathub_search(query: str, fetch=None) -> list[dict]:
    """Search Flathub (``POST /api/v2/search``). Returns the hits, best first."""
    request = urllib.request.Request(
        f"{FLATHUB_API}/search",
        data=json.dumps({"query": query}).encode(),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        if fetch is not None:
            raw = fetch(request)
        else:
            with urllib.request.urlopen(request, timeout=15) as response:
                raw = response.read()
        data = json.loads(raw)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise MetadataUnavailableError("Porch couldn't search Flathub.", str(exc)) from exc
    return list(data.get("hits") or []) if isinstance(data, dict) else []
