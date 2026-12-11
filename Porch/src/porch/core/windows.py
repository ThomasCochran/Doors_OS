# SPDX-License-Identifier: GPL-3.0-or-later
"""Help for Windows programs (``.exe`` / ``.msi``).

Linux can't install Windows programs directly. Porch works out which program
the file is (from its name and the version info inside it) and offers, in
order: the native Linux version, good alternatives, or setting the Windows
program up itself, with Lutris (game launchers it has a tested script for) or
Bottles (everything else), and an honest note that some won't work. The
setting up is done by :mod:`porch.core.wine`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from porch.core.errors import BadFileError, reading
from porch.core.log import get_logger
from porch.core.wine import BOTTLES_ID, LUTRIS_ID, LutrisGame, installer_type

log = get_logger("windows")

MZ = b"MZ"
OLE = bytes.fromhex("D0CF11E0A1B11AE1")
MIME_TYPES = [
    "application/x-ms-dos-executable",
    "application/x-msdownload",
    "application/vnd.microsoft.portable-executable",
    "application/x-msi",
    "application/x-ms-installer",
]
HONESTY = (
    "Porch sets it up for you with Bottles, which runs Windows programs using Wine. Many "
    "simple programs work well, but some don't work at all, especially games with "
    "anti-cheat, programs that need special drivers, and some big creative suites. If "
    "there's a Linux version or a good alternative, that's usually the better choice."
)
LUTRIS_HONESTY = (
    "Lutris has a tested install script for {name}: Porch starts it, and Lutris downloads "
    "{name} and sets it up with the fixes it needs. Most games from it work; games with "
    "anti-cheat sometimes don't."
)
NOISE = re.compile(
    r"(setup|installer|install|win(dows)?(32|64)?|x64|x86|amd64|arm64|64bit|32bit|"
    r"full|offline|online|stub|latest|release|user|portable|bin|exe|msi)",
)


@dataclass(frozen=True)
class FlathubApp:
    flathub: str
    name: str
    why: str = ""


@dataclass
class WindowsProgram:
    path: str
    kind: str  # "exe" or "msi"
    product_name: str = ""
    company: str = ""
    description: str = ""
    version: str = ""
    size: int = 0
    installer_type: str = ""  # "Inno Setup", "Nullsoft.NSIS"… if Porch recognised one

    is_bundle = False
    is_appimage = False
    is_deb = False
    is_windows = True
    is_runtime = False
    is_flathub = False
    signed = False
    title = ""
    branch = ""
    homepage = ""

    @property
    def name(self) -> str:
        return self.product_name or self.description or Path(self.path).stem

    @property
    def app_id(self) -> str:
        return f"windows.{re.sub(r'[^A-Za-z0-9]+', '-', self.name).strip('-') or 'program'}"

    @property
    def ref_string(self) -> str:
        return f"windows/{Path(self.path).name}"

    @property
    def url(self) -> str:
        return ""

    @property
    def source_label(self) -> str:
        return f"the file {Path(self.path).name}"


@dataclass
class Suggestion:
    """What Porch recommends for a Windows program."""

    program: WindowsProgram
    entry_id: str = ""
    windows_name: str = ""
    native: FlathubApp | None = None
    alternatives: list[FlathubApp] = field(default_factory=list)
    lutris: LutrisGame | None = None  # set it up with this Lutris install script

    @property
    def matched(self) -> bool:
        return bool(self.entry_id)


# --- reading the file ----------------------------------------------------------------

VERSION_KEYS = ("ProductName", "CompanyName", "FileDescription", "ProductVersion")


def _utf16_value_after(data: bytes, key: str) -> str:
    """Find ``key`` in a VS_VERSIONINFO String block and return its UTF-16 value."""
    needle = key.encode("utf-16-le") + b"\0\0"
    pos = data.rfind(needle)
    if pos < 0:
        return ""
    pos += len(needle)
    pos += (-pos) % 4  # values are 32-bit aligned
    end = pos
    while end + 1 < len(data) and data[end : end + 2] != b"\0\0":
        end += 2
    try:
        value = data[pos:end].decode("utf-16-le").strip()
    except UnicodeDecodeError:
        return ""
    return value if value.isprintable() and len(value) < 200 else ""


def read_version_info(data: bytes) -> dict[str, str]:
    marker = "StringFileInfo".encode("utf-16-le")
    start = data.rfind(marker)
    if start < 0:
        return {}
    block = data[start : start + 16384]
    return {k: v for k in VERSION_KEYS if (v := _utf16_value_after(block, k))}


def read_windows_file(path: str | Path, max_read: int = 256 * 1024 * 1024) -> WindowsProgram:
    path = Path(path)
    with reading(path), path.open("rb") as fh:
        size = path.stat().st_size
        head = fh.read(8)
        fh.seek(0)
        data = fh.read(max_read) if head[:2] == MZ else b""
    if head[:2] == MZ:
        info = read_version_info(data)
        return WindowsProgram(
            str(path),
            "exe",
            product_name=info.get("ProductName", ""),
            company=info.get("CompanyName", ""),
            description=info.get("FileDescription", ""),
            version=info.get("ProductVersion", ""),
            size=size,
            installer_type=installer_type(data),
        )
    if head == OLE or path.suffix.lower() == ".msi":
        return WindowsProgram(str(path), "msi", size=size)
    raise BadFileError("This isn't a Windows program.", "no MZ or OLE header")


# --- matching ---------------------------------------------------------------------------


def load_alternatives(path: Path | None = None) -> list[dict]:
    text = (
        path.read_text()
        if path
        else resources.files("porch").joinpath("data", "windows-alternatives.json").read_text()
    )
    return json.loads(text)["apps"]


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9+]", "", text.lower())


def normalize(text: str) -> str:
    """``"Firefox Setup 131.0.3.exe"`` → ``"firefox"`` (versions and installer words removed)."""
    text = text.lower()
    text = re.sub(r"\.(exe|msi|zip)$", "", text)
    text = re.sub(r"(?<![a-z0-9])v?\d+([._-]\d+)*", " ", text)  # version numbers
    text = NOISE.sub(" ", text)
    return _alnum(text)


def _score(pattern: str, raw: str, clean: str) -> int:
    """How well ``pattern`` matches a file/product name (0 = not at all)."""
    pat = _alnum(pattern)
    if not pat:
        return 0
    if pat in (clean, raw):
        return 1000
    if raw.startswith(pat) or clean.startswith(pat):
        return 100 + len(pat)
    if len(pat) >= 5 and (pat in raw or pat in clean):
        return len(pat)  # long, distinctive names may appear anywhere
    return 0


def _to_app(item: dict) -> FlathubApp:
    return FlathubApp(item["flathub"], item["name"], item.get("why", ""))


def suggest(program: WindowsProgram, apps: list[dict] | None = None) -> Suggestion:
    apps = apps if apps is not None else load_alternatives()
    names = [n for n in (program.product_name, program.description, Path(program.path).name) if n]
    forms = [(_alnum(re.sub(r"\.(exe|msi|zip)$", "", n.lower())), normalize(n)) for n in names]
    best: tuple[int, dict] | None = None
    for app in apps:
        for pattern in app["match"]:
            for raw, clean in forms:
                score = _score(pattern, raw, clean)
                if score and (best is None or score > best[0]):
                    best = (score, app)
    if best is None:
        return Suggestion(program)
    app = best[1]
    return Suggestion(
        program,
        app["id"],
        app["windows_name"],
        _to_app(app["native"]) if app.get("native") else None,
        [_to_app(a) for a in app.get("alternatives", [])],
        LutrisGame(app["lutris"]["slug"], app["lutris"]["name"]) if app.get("lutris") else None,
    )


def validate_alternatives(apps: list[dict]) -> list[str]:
    """Problems in the contributed list (used by the test suite)."""
    problems = []
    seen = set()
    id_re = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+){2,}$")
    for app in apps:
        where = app.get("id", "?")
        if where in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(where)
        problems += [
            f"{where}: missing {key}" for key in ("id", "windows_name", "match") if not app.get(key)
        ]
        if not app.get("native") and not app.get("alternatives") and not app.get("lutris"):
            problems.append(
                f"{where}: needs a native app, at least one alternative, or a Lutris script"
            )
        lutris = app.get("lutris")
        if lutris is not None:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(lutris.get("slug", ""))):
                problems.append(f"{where}: bad Lutris slug {lutris.get('slug')!r}")
            if not lutris.get("name"):
                problems.append(f"{where}: Lutris script without a name")
        for item in [app.get("native")] + list(app.get("alternatives", [])):
            if item is None:
                continue
            if not id_re.match(item.get("flathub", "")):
                problems.append(f"{where}: bad Flathub id {item.get('flathub')!r}")
            if not item.get("name"):
                problems.append(f"{where}: alternative without a name")
    return problems


# --- Bottles and Lutris -----------------------------------------------------------------


def flatpak_app_installed(app_id: str, installers=None) -> bool:
    """Is the Flatpak app ``app_id`` installed, for this user or for everyone?"""
    from porch.core.flatpak_backend import load_flatpak
    from porch.core.installed import default_installers

    try:
        Flatpak, GLib, _ = load_flatpak()
    except Exception:  # noqa: BLE001
        return False
    for installer in installers or default_installers():
        try:
            refs = installer.installation.list_installed_refs_by_kind(Flatpak.RefKind.APP, None)
        except Exception:  # noqa: BLE001 - e.g. no system installation
            continue
        if any(r.get_name() == app_id for r in refs):
            return True
    return False


def bottles_installed(installers=None) -> bool:
    return flatpak_app_installed(BOTTLES_ID, installers)


def lutris_installed(installers=None) -> bool:
    return flatpak_app_installed(LUTRIS_ID, installers)


def open_bottles() -> None:
    """Open Bottles itself (for its one-time setup, which downloads its Windows tools)."""
    from gi.repository import Gio, GLib

    from porch.core.errors import PorchError

    info = Gio.DesktopAppInfo.new(f"{BOTTLES_ID}.desktop")
    if info is None:
        raise PorchError("Bottles isn't installed.")
    try:
        info.launch([], None)
    except GLib.Error as exc:
        raise PorchError("Bottles couldn't be started.", str(exc.message)) from exc
