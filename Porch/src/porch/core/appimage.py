# SPDX-License-Identifier: GPL-3.0-or-later
"""AppImage support: read, install (copy + menu entry), uninstall.

AppImages are **not sandboxed**: once started they can do anything the user
can. Porch says so plainly before installing one. Porch reads everything it
needs from the file without running it (see :mod:`porch.core.squashfs`).
"""

from __future__ import annotations

import configparser
import ctypes.util
import errno
import hashlib
import mmap
import os
import re
import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from porch.core.appstream import AppDetails, details_from_appstream_xml
from porch.core.errors import BadFileError, CancelledError, PorchError, reading
from porch.core.log import get_logger
from porch.core.paths import data_dir
from porch.core.registry import Registry, RegistryEntry
from porch.core.shortcuts import remove_desktop_shortcut
from porch.core.squashfs import SquashFS

log = get_logger("appimage")

MIME_TYPES = ["application/vnd.appimage", "application/x-iso9660-appimage"]
ELF_MAGIC = b"\x7fELF"
MAX_SIZE = 8 * 1024 * 1024 * 1024  # refuse absurd files rather than read them


def appimage_type(head: bytes) -> int:
    """0 = not an AppImage, 1 = type 1 (ISO 9660), 2 = type 2 (SquashFS)."""
    if head[:4] != ELF_MAGIC or len(head) < 11:
        return 0
    if head[8:11] == b"AI\x02":
        return 2
    if head[8:11] == b"AI\x01":
        return 1
    return 0


def squashfs_offset(data: bytes) -> int:
    """Where the SquashFS image starts: right after the ELF runtime's section headers."""
    endian = "<" if data[5] == 1 else ">"
    if data[4] == 2:  # 64-bit
        shoff = struct.unpack_from(endian + "Q", data, 0x28)[0]
        shentsize, shnum = struct.unpack_from(endian + "HH", data, 0x3A)
    else:
        shoff = struct.unpack_from(endian + "I", data, 0x20)[0]
        shentsize, shnum = struct.unpack_from(endian + "HH", data, 0x2E)
    return shoff + shentsize * shnum


def _desktop_entry(text: str) -> dict[str, str]:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    try:
        parser.read_string(text)
    except configparser.Error:
        return {}
    return dict(parser["Desktop Entry"]) if parser.has_section("Desktop Entry") else {}


def make_app_id(stem: str, metainfo_id: str = "") -> str:
    """A stable, reverse-DNS-looking ID for the registry."""
    candidate = metainfo_id.removesuffix(".desktop") or stem
    candidate = re.sub(r"[^A-Za-z0-9._-]", "-", candidate).strip(".-") or "app"
    if "." not in candidate:
        candidate = f"appimage.{candidate}"
    return candidate


@dataclass
class AppImageInfo:
    path: str
    type: int
    name: str
    app_id: str
    version: str = ""
    comment: str = ""
    desktop_entry: dict[str, str] = field(default_factory=dict)
    icon: bytes = b""
    icon_ext: str = ".png"
    needs_libfuse2: bool = False
    size: int = 0
    details: AppDetails | None = None

    # Shared interface with FlatpakRef / FlatpakBundle (see inspect.py).
    is_bundle = False
    is_appimage = True
    is_deb = False
    is_windows = False
    is_runtime = False
    is_flathub = False
    signed = False
    title = ""
    homepage = ""
    branch = ""

    @property
    def kind(self) -> str:
        return "appimage"

    @property
    def ref_string(self) -> str:
        return f"appimage/{self.app_id}"

    @property
    def url(self) -> str:
        return ""

    @property
    def source_label(self) -> str:
        return f"the file {Path(self.path).name}"


def read_appimage(path: str | os.PathLike) -> AppImageInfo:
    path = Path(path)
    with reading(path), path.open("rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        if size > MAX_SIZE:
            raise BadFileError("This file is too large to be an app.", f"{size} bytes")
        if size < 16:
            raise BadFileError("This file isn't an AppImage.", "too short")
        # AppImages are often hundreds of megabytes and Porch needs a few kilobytes
        # of them: map the file instead of loading it all into memory.
        with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return _read_appimage(path, data, size)


def _read_appimage(path: Path, data, size: int) -> AppImageInfo:
    kind = appimage_type(data[:16])
    if kind == 0:
        raise BadFileError("This file isn't an AppImage.", "missing the AppImage magic bytes")
    stem = path.name.removesuffix(".AppImage").removesuffix(".appimage")
    stem = re.sub(r"[-_]?(x86_64|amd64|aarch64|arm64|i386|i686)$", "", stem, flags=re.I)
    if kind == 1:
        # Old ISO 9660 format: run-able, but Porch can't look inside it.
        return AppImageInfo(str(path), 1, stem, make_app_id(stem), size=size)

    try:
        fs = SquashFS(data, squashfs_offset(data))
        fs.listdir("/")
    except (BadFileError, struct.error, IndexError, FileNotFoundError) as exc:
        raise BadFileError("This AppImage is damaged and can't be read.", str(exc)) from exc

    desktop_name, entry = _read_desktop_entry(fs)
    metainfo_id, details = _read_metainfo(fs)
    icon, icon_ext = _read_icon(fs, entry.get("Icon", ""))

    name = entry.get("Name") or (details.name if details else "") or stem
    version = entry.get("X-AppImage-Version", "") or (details.version if details else "")
    return AppImageInfo(
        path=str(path),
        type=2,
        name=name,
        app_id=make_app_id(desktop_name.removesuffix(".desktop") or stem, metainfo_id),
        version=version,
        comment=entry.get("Comment", "") or (details.summary if details else ""),
        desktop_entry=entry,
        icon=icon,
        icon_ext=icon_ext,
        needs_libfuse2=data.find(b"libfuse.so.2", 0, fs.base) != -1,  # in the ELF runtime
        size=size,
        details=details,
    )


def _read_desktop_entry(fs: SquashFS) -> tuple[str, dict[str, str]]:
    """The first ``.desktop`` file in the image's top folder: (file name, its keys)."""
    for name in fs.listdir("/"):
        if name.endswith(".desktop"):
            try:
                text = fs.read_file(name, 256 * 1024).decode("utf-8", "replace")
            except (FileNotFoundError, BadFileError):
                return "", {}
            return name, _desktop_entry(text)
    return "", {}


def _read_metainfo(fs: SquashFS) -> tuple[str, AppDetails | None]:
    """The AppStream component ID and details, if the image ships a metainfo file.

    The ID is kept even when the details can't be parsed: it still names the app.
    """
    component_id = ""
    for folder in ("usr/share/metainfo", "usr/share/appdata"):
        try:
            names = fs.listdir(folder)
        except (FileNotFoundError, NotADirectoryError, BadFileError):
            continue
        xml_name = next((n for n in names if n.endswith(".xml")), None)
        if xml_name is None:
            continue
        try:
            raw = fs.read_file(f"{folder}/{xml_name}", 512 * 1024)
            component_id = _component_id(raw)
            wrapped = b"<components>" + _strip_xml_decl(raw) + b"</components>"
            details = details_from_appstream_xml(wrapped, component_id) if component_id else None
        except Exception:  # noqa: BLE001 - metadata is optional
            details = None
        if details:
            return component_id, details
    return component_id, None


def _read_icon(fs: SquashFS, icon_name: str) -> tuple[bytes, str]:
    """The app's icon and its file extension (``.png`` or ``.svg``)."""
    candidates = [".DirIcon"]
    if icon_name:
        candidates += [icon_name + ".png", icon_name + ".svg"]
    for candidate in candidates:
        try:
            icon = fs.read_file(candidate, 4 * 1024 * 1024)
        except (FileNotFoundError, BadFileError):
            continue
        return icon, ".svg" if icon.lstrip()[:5] in (b"<?xml", b"<svg ") else ".png"
    return b"", ".png"


def _strip_xml_decl(raw: bytes) -> bytes:
    return re.sub(rb"^\s*<\?xml[^>]*\?>", b"", raw)


def _component_id(raw: bytes) -> str:
    match = re.search(rb"<id>\s*([^<\s]+)\s*</id>", raw)
    return match.group(1).decode("utf-8", "replace") if match else ""


# --- FUSE ------------------------------------------------------------------------


@dataclass(frozen=True)
class FuseStatus:
    ok: bool
    message: str = ""
    fix_command: str = ""


def _os_release() -> dict[str, str]:
    try:
        text = Path("/etc/os-release").read_text()
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            out[key] = value.strip().strip('"')
    return out


# Releases from before the "t64" rename of libfuse2 (Ubuntu 24.04, Debian 13).
PRE_T64_UBUNTU = {"bionic", "focal", "jammy", "kinetic", "lunar", "mantic"}
PRE_T64_DEBIAN = {"10", "11", "12"}
PRE_T64_DEBIAN_CODENAMES = {"buster", "bullseye", "bookworm"}


def fuse_fix_command(os_release: dict[str, str] | None = None) -> str:
    info = os_release if os_release is not None else _os_release()
    family = f"{info.get('ID', '')} {info.get('ID_LIKE', '')}".lower()
    if "ubuntu" in family or "debian" in family:
        # Mint and Zorin set UBUNTU_CODENAME to the Ubuntu release they're built on.
        ubuntu = info.get("UBUNTU_CODENAME") or (
            info.get("VERSION_CODENAME", "") if info.get("ID") == "ubuntu" else ""
        )
        # LMDE and friends number their own releases but name the Debian one.
        debian = info.get("DEBIAN_CODENAME") or (
            info.get("VERSION_CODENAME", "") if info.get("ID") == "debian" else ""
        )
        if ubuntu:
            old = ubuntu in PRE_T64_UBUNTU
        elif debian:
            old = debian in PRE_T64_DEBIAN_CODENAMES
        else:
            old = info.get("VERSION_ID", "").split(".")[0] in PRE_T64_DEBIAN
        return f"sudo apt install {'libfuse2' if old else 'libfuse2t64'}"
    if "fedora" in family or "rhel" in family:
        return "sudo dnf install fuse-libs"
    if "arch" in family:
        return "sudo pacman -S fuse2"
    if "suse" in family:
        return "sudo zypper install libfuse2"
    return ""


def fuse_status(
    info: AppImageInfo, find_library=ctypes.util.find_library, which=shutil.which
) -> FuseStatus:
    if info.type != 2:
        return FuseStatus(True)
    if info.needs_libfuse2:
        if find_library("fuse"):
            return FuseStatus(True)
        return FuseStatus(
            False,
            (
                "This AppImage needs FUSE 2 (libfuse2), which isn't installed. Porch can set "
                "the app up to work without it (it starts a little slower), or you can install "
                "FUSE 2."
            ),
            fuse_fix_command(),
        )
    if which("fusermount3") or which("fusermount"):
        return FuseStatus(True)
    return FuseStatus(
        False,
        (
            "This AppImage needs FUSE, which isn't installed. Porch can set the app up to work "
            "without it (it starts a little slower), or you can install FUSE."
        ),
        fuse_fix_command(),
    )


# --- installing -------------------------------------------------------------------


def default_folder() -> Path:
    override = os.environ.get("PORCH_APPIMAGE_DIR")
    if override:
        return Path(override)
    from porch.core.config import load_settings

    return load_settings().appimage_path


def applications_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "applications"


def desktop_value(value: str) -> str:
    """Make a value safe for one line of a .desktop file (no line breaks/control chars)."""
    return "".join(ch for ch in str(value) if ch.isprintable()).strip()


def _safe_filename(name: str, version: str) -> str:
    """``Name-1.2.AppImage``. Both parts come from inside the AppImage, so nothing
    that could leave the folder (``/``, ``..``) or hide the file (a leading dot) survives."""
    base = re.sub(r"[^A-Za-z0-9._ -]", "", name).strip(" .-") or "App"
    base = base.replace(" ", "-")
    version = re.sub(r"[^A-Za-z0-9._+~-]", "", version).strip(".-")
    return f"{base}-{version}.AppImage" if version else f"{base}.AppImage"


# Keys copied from the AppImage's own .desktop file into Porch's menu entry.
COPIED_KEYS = (
    "GenericName",
    "Comment",
    "Categories",
    "Keywords",
    "MimeType",
    "StartupWMClass",
    "Terminal",
)
RESERVED = set(" \t\n\"'\\><~|&;$*?#()`")


def quote_exec_arg(arg: str) -> str:
    """Quote one argument for a .desktop ``Exec=`` line (Desktop Entry spec rules)."""
    if not arg or any(ch in RESERVED for ch in arg):
        escaped = "".join("\\" + ch if ch in '"`$\\' else ch for ch in arg)
        arg = f'"{escaped}"'
    # The whole value is also a key-file string, where a backslash must be doubled.
    return arg.replace("\\", "\\\\")


def _exec_line(target: Path, original_exec: str, no_fuse: bool) -> str:
    """Point Exec at the installed file, keeping field codes like %U."""
    codes = [part for part in original_exec.split() if part.startswith("%")][:1]
    cmd = quote_exec_arg(str(target))
    if no_fuse:
        cmd = f"env APPIMAGE_EXTRACT_AND_RUN=1 {cmd}"
    return " ".join([cmd, *codes])


class AppImageInstaller:
    def __init__(
        self,
        folder: Path | None = None,
        registry: Registry | None = None,
        apps_dir: Path | None = None,
        icons_dir: Path | None = None,
    ):
        self.folder = Path(folder) if folder else default_folder()
        self.registry = registry or Registry()
        self.apps_dir = Path(apps_dir) if apps_dir else applications_dir()
        self.icons_dir = Path(icons_dir) if icons_dir else data_dir() / "icons"

    def desktop_path(self, app_id: str) -> Path:
        return self.apps_dir / f"porch-appimage-{app_id}.desktop"

    def installed(self, app_id: str) -> RegistryEntry | None:
        entry = self.registry.get(app_id)
        return entry if entry and entry.kind == "appimage" else None

    def install(
        self, info: AppImageInfo, no_fuse: bool = False, progress=None, cancellable=None
    ) -> RegistryEntry:
        def step(fraction: float, text: str) -> None:
            if progress:
                progress(fraction, text)

        self.folder.mkdir(parents=True, exist_ok=True)
        previous = self.installed(info.app_id)
        target = self.folder / _safe_filename(info.name, info.version)

        step(0.05, f"Copying {info.name} to {self.folder}")
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=".porch-", suffix=".AppImage")
        os.close(fd)
        try:
            digest = hashlib.sha256()
            with open(info.path, "rb") as src, open(tmp, "wb") as dst:
                copied = 0
                while chunk := src.read(1024 * 1024):
                    if cancellable is not None and cancellable.is_cancelled():
                        raise InterruptedError("cancelled")
                    dst.write(chunk)
                    digest.update(chunk)
                    copied += len(chunk)
                    if info.size:
                        step(
                            0.05 + 0.8 * copied / info.size,
                            f"Copying {info.name}",
                        )
            os.chmod(tmp, 0o755)
            os.replace(tmp, target)
        except InterruptedError as exc:
            Path(tmp).unlink(missing_ok=True)
            raise CancelledError("The installation was cancelled.") from exc
        except OSError as exc:
            Path(tmp).unlink(missing_ok=True)
            if exc.errno == errno.ENOSPC:
                raise PorchError("There isn't enough free disk space.", str(exc)) from exc
            raise PorchError(f"Porch couldn't copy the app to {self.folder}.", str(exc)) from exc

        step(0.9, "Adding it to your app menu")
        icon_path = ""
        if info.icon:
            self.icons_dir.mkdir(parents=True, exist_ok=True)
            icon_file = self.icons_dir / f"{info.app_id}{info.icon_ext}"
            icon_file.write_bytes(info.icon)
            icon_path = str(icon_file)
        desktop = self.write_desktop_file(info, target, icon_path, no_fuse)

        if (
            previous
            and previous.path
            and Path(previous.path) != target
            and str(previous.path) in self.removable_files(previous)
        ):
            Path(previous.path).unlink(missing_ok=True)  # replaced by the new version

        entry = RegistryEntry(
            app_id=info.app_id,
            kind="appimage",
            name=info.name,
            version=info.version,
            path=str(target),
            desktop_file=str(desktop),
            icon=icon_path,
            installed_size=info.size,
            extra={"sha256": digest.hexdigest(), "no_fuse": no_fuse},
        )
        self.registry.add(entry)
        _update_desktop_database(self.apps_dir)
        step(1.0, "Done")
        log.info("installed AppImage %s → %s", info.app_id, target)
        return entry

    def write_desktop_file(
        self, info: AppImageInfo, target: Path, icon: str, no_fuse: bool
    ) -> Path:
        entry = info.desktop_entry
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={desktop_value(info.name)}",
            f"Exec={_exec_line(target, entry.get('Exec', ''), no_fuse)}",
            f"TryExec={target}",
            f"Icon={icon or 'application-x-executable'}",
            "X-Porch-AppImage=true",
            f"X-Porch-AppId={info.app_id}",
        ]
        lines += [f"{key}={desktop_value(entry[key])}" for key in COPIED_KEYS if entry.get(key)]
        if "Comment" not in entry and info.comment:
            lines.append(f"Comment={desktop_value(info.comment)}")
        self.apps_dir.mkdir(parents=True, exist_ok=True)
        path = self.desktop_path(info.app_id)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def launch(self, app_id: str) -> None:
        entry = self.installed(app_id)
        if entry is None or not Path(entry.path).exists():
            raise PorchError(f"“{app_id}” isn't installed, so it can't be started.")
        env = dict(os.environ)
        if entry.extra.get("no_fuse"):
            env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        try:
            subprocess.Popen(
                [entry.path],
                env=env,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise PorchError("The app couldn't be started.", str(exc)) from exc

    def removable_files(self, entry: RegistryEntry) -> list[str]:
        """The files Porch may delete for ``entry``, never anything else.

        The registry is a plain JSON file; if it were edited or damaged it must not be
        able to make Porch delete arbitrary files.
        """
        safe = []
        path = Path(entry.path) if entry.path else None
        if (
            path
            and path.suffix == ".AppImage"
            and not path.is_symlink()
            and (not path.exists() or path.is_file())
        ):
            safe.append(str(path))
        elif entry.path:
            log.warning(
                "not deleting %s: doesn't look like an AppImage Porch installed", entry.path
            )
        desktop = Path(entry.desktop_file) if entry.desktop_file else None
        if (
            desktop
            and desktop.parent == self.apps_dir
            and desktop.name.startswith("porch-appimage-")
            and desktop.suffix == ".desktop"
        ):
            safe.append(str(desktop))
        icon = Path(entry.icon) if entry.icon else None
        if icon and icon.parent == self.icons_dir:
            safe.append(str(icon))
        return safe

    def uninstall(self, app_id: str) -> RegistryEntry:
        entry = self.installed(app_id)
        if entry is None:
            raise PorchError(f"“{app_id}” isn't an AppImage installed by Porch.")
        for item in self.removable_files(entry):
            try:
                Path(item).unlink(missing_ok=True)
            except OSError as exc:
                raise PorchError(f"Porch couldn't remove {item}.", str(exc)) from exc
        self.registry.remove(app_id)
        _update_desktop_database(self.apps_dir)
        if entry.desktop_file:
            remove_desktop_shortcut(Path(entry.desktop_file).name, f"X-Porch-AppId={app_id}")
        log.info("uninstalled AppImage %s", app_id)
        return entry


def _update_desktop_database(folder: Path) -> None:
    if shutil.which("update-desktop-database"):
        try:
            subprocess.run(
                ["update-desktop-database", str(folder)],
                capture_output=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
