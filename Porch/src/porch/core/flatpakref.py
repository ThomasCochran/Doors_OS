# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading ``.flatpakref`` files.

A flatpakref is a small INI-style "key file" that points at one app in one
repository. It never contains the app itself, only where to get it.
"""

from __future__ import annotations

import configparser
import os
import platform
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from porch.core.errors import BadFileError, reading

GROUP = "Flatpak Ref"
MAX_SIZE = 1024 * 1024  # real flatpakrefs are ~4 KB; anything huge is not one


@dataclass(frozen=True)
class FlatpakRef:
    name: str
    url: str
    branch: str = "stable"
    title: str = ""
    homepage: str = ""
    icon: str = ""
    runtime_repo: str = ""
    suggest_remote_name: str = ""
    gpg_key: str = ""
    collection_id: str = ""
    is_runtime: bool = False
    raw: bytes = b""

    is_bundle = False
    is_appimage = False
    is_deb = False
    is_windows = False

    @property
    def kind(self) -> str:
        return "runtime" if self.is_runtime else "app"

    @property
    def arch(self) -> str:
        return default_arch()

    @property
    def ref_string(self) -> str:
        """The full Flatpak ref, e.g. ``app/org.gnome.Calculator/x86_64/stable``."""
        return f"{self.kind}/{self.name}/{self.arch}/{self.branch}"

    @property
    def is_flathub(self) -> bool:
        return is_flathub_url(self.url)

    @property
    def remote_name(self) -> str:
        return self.suggest_remote_name or ("flathub" if self.is_flathub else "")

    @property
    def source_label(self) -> str:
        """Where the app comes from, in words a person recognises."""
        if self.is_flathub:
            return "Flathub"
        return self.suggest_remote_name or self.url


def is_flathub_url(url: str) -> bool:
    """Is ``url`` really on flathub.org? (Not just a link with that text somewhere in it.)

    Porch shows Flathub's name, details and "verified" badge for such links, so
    ``https://example.com/flathub.org/`` must not count.
    """
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    return parsed.scheme == "https" and (host == "flathub.org" or host.endswith(".flathub.org"))


def default_arch() -> str:
    machine = platform.machine()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(machine.lower(), machine)


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "yes"}


def parse_flatpakref(data: bytes | str) -> FlatpakRef:
    """Parse the contents of a flatpakref. Raises :class:`BadFileError`."""
    raw = data.encode() if isinstance(data, str) else data
    if len(raw) > MAX_SIZE:
        raise BadFileError("This file is too big to be an app link.", f"{len(raw)} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BadFileError("This file isn't a valid app link (it isn't text).", str(exc)) from exc

    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # keys are case-sensitive in key files
    try:
        parser.read_string(text)
    except configparser.MissingSectionHeaderError as exc:
        raise BadFileError("This file isn't a Flatpak app link.", str(exc)) from exc
    except configparser.Error as exc:
        raise BadFileError("This app link is damaged and can't be read.", str(exc)) from exc

    if not parser.has_section(GROUP):
        raise BadFileError("This file isn't a Flatpak app link.", f"missing [{GROUP}] section")
    section = parser[GROUP]

    name = section.get("Name", "").strip()
    url = section.get("Url", "").strip()
    missing = [key for key, val in (("Name", name), ("Url", url)) if not val]
    if missing:
        raise BadFileError(
            "This app link is incomplete.", "missing required keys: " + ", ".join(missing)
        )
    if "/" in name or " " in name:
        raise BadFileError("This app link has an invalid app name.", f"Name={name!r}")

    return FlatpakRef(
        name=name,
        url=url,
        branch=section.get("Branch", "").strip() or "stable",
        title=section.get("Title", "").strip(),
        homepage=section.get("Homepage", "").strip(),
        icon=section.get("Icon", "").strip(),
        runtime_repo=section.get("RuntimeRepo", "").strip(),
        suggest_remote_name=section.get("SuggestRemoteName", "").strip(),
        gpg_key=section.get("GPGKey", "").strip(),
        collection_id=section.get("DeployCollectionID", section.get("CollectionID", "")).strip(),
        is_runtime=_truthy(section.get("IsRuntime", "false")),
        raw=raw,
    )


def load_flatpakref(path: str | os.PathLike) -> FlatpakRef:
    path = Path(path)
    with reading(path), path.open("rb") as fh:
        data = fh.read(MAX_SIZE + 1)
    return parse_flatpakref(data)
