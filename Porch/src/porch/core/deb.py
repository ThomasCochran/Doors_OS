# SPDX-License-Identifier: GPL-3.0-or-later
"""Debian packages (``.deb``), an advanced option on Debian/Ubuntu-family systems.

A ``.deb`` installs with full administrator access: its scripts run as root
and its files go anywhere on the system. Porch reads the package's details
itself (``ar`` + ``tar``, no ``dpkg`` needed), warns clearly, suggests a
Flathub alternative when there is one, and installs through PackageKit.
"""

from __future__ import annotations

import io
import lzma
import os
import platform
import re
import shutil
import subprocess
import tarfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from porch.core.errors import BadFileError, PorchError, reading
from porch.core.log import get_logger

log = get_logger("deb")

AR_MAGIC = b"!<arch>\n"
MAINTAINER_SCRIPTS = ("preinst", "postinst", "prerm", "postrm", "config")
DEBIAN_FAMILY = (
    "debian",
    "ubuntu",
    "linuxmint",
    "mint",
    "pop",
    "zorin",
    "elementary",
    "neon",
    "kali",
    "raspbian",
    "devuan",
    "pureos",
)


def os_release(path: str = "/etc/os-release") -> dict[str, str]:
    try:
        text = Path(path).read_text()
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip()] = value.strip().strip('"')
    return out


def is_debian_family(release: dict[str, str] | None = None) -> bool:
    """Should Porch offer .deb support at all on this computer?"""
    if os.environ.get("PORCH_FORCE_DEB") == "1":
        return True
    info = release if release is not None else os_release()
    words = f"{info.get('ID', '')} {info.get('ID_LIKE', '')}".lower().split()
    return any(w in DEBIAN_FAMILY for w in words)


def system_name(release: dict[str, str] | None = None) -> str:
    info = release if release is not None else os_release()
    return info.get("PRETTY_NAME") or info.get("NAME") or "this system"


def dpkg_architecture() -> str:
    if shutil.which("dpkg"):
        try:
            out = subprocess.run(
                ["dpkg", "--print-architecture"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            ).stdout.strip()
            if out:
                return out
        except (OSError, subprocess.SubprocessError):
            pass
    machine = platform.machine().lower()
    return {
        "x86_64": "amd64",
        "aarch64": "arm64",
        "armv7l": "armhf",
        "i686": "i386",
        "i386": "i386",
        "ppc64le": "ppc64el",
        "riscv64": "riscv64",
    }.get(machine, machine)


# --- reading the package -------------------------------------------------------------


MAX_CONTROL_SIZE = 64 * 1024 * 1024  # control archives are a few kilobytes


def read_ar(source: bytes | BinaryIO, wanted=None) -> dict[str, bytes]:
    """Members of an ``ar`` archive (the container format of .deb files).

    ``source`` is the archive's bytes or an open file. With ``wanted`` (a function of
    the member name), only those members are read; the rest map to ``b""``. That way
    Porch never loads a package's (often huge) ``data.tar`` just to show its details.
    """
    fh = io.BytesIO(source) if isinstance(source, bytes | bytearray) else source
    if fh.read(len(AR_MAGIC)) != AR_MAGIC:
        raise BadFileError("This file isn't a Debian package.", "missing ar magic")
    members: dict[str, bytes] = {}
    while len(header := fh.read(60)) == 60:
        name = header[:16].decode("ascii", "replace").strip().rstrip("/")
        try:
            size = int(header[48:58].decode("ascii").strip())
        except ValueError as exc:
            raise BadFileError("This Debian package is damaged.", "bad ar header") from exc
        if size < 0:
            raise BadFileError("This Debian package is damaged.", "bad ar member size")
        if wanted is None or wanted(name):
            if size > MAX_CONTROL_SIZE and wanted is not None:
                raise BadFileError("This Debian package is damaged.", f"{name} is too large")
            members[name] = fh.read(size)
            fh.seek(size % 2, os.SEEK_CUR)
        else:
            members[name] = b""
            fh.seek(size + size % 2, os.SEEK_CUR)
    return members


def parse_control(text: str) -> dict[str, str]:
    """RFC-822-style control file; continuation lines are kept (for Description)."""
    fields: dict[str, str] = {}
    key = None
    for line in text.splitlines():
        if line[:1] in (" ", "\t") and key:
            fields[key] += "\n" + line[1:]
        elif ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            fields[key] = value.strip()
    return fields


def parse_depends(value: str) -> list[str]:
    """``libc6 (>= 2.34), libgtk-3-0 | libgtk-4-1`` → readable list."""
    return [part.strip() for part in value.split(",") if part.strip()]


def _description(raw: str) -> tuple[str, str]:
    lines = raw.split("\n")
    summary = lines[0].strip()
    body = []
    for line in lines[1:]:
        line = line.strip()
        body.append("" if line == "." else line)
    return summary, "\n".join(body).strip()


@dataclass
class DebPackage:
    path: str
    package: str
    version: str
    architecture: str
    maintainer: str = ""
    summary: str = ""
    description: str = ""
    homepage: str = ""
    section: str = ""
    installed_size: int = 0  # bytes
    depends: list[str] = field(default_factory=list)
    scripts: list[str] = field(default_factory=list)  # maintainer scripts that run as root

    # Shared interface with the other app-file types (see inspect.py).
    is_bundle = False
    is_appimage = False
    is_deb = True
    is_windows = False
    is_runtime = False
    is_flathub = False
    signed = False
    title = ""
    branch = ""

    @property
    def name(self) -> str:
        return self.package

    @property
    def app_id(self) -> str:
        return self.package

    @property
    def kind(self) -> str:
        return "deb"

    @property
    def ref_string(self) -> str:
        return f"deb/{self.package}/{self.architecture}/{self.version}"

    @property
    def url(self) -> str:
        return ""

    @property
    def source_label(self) -> str:
        return f"the file {Path(self.path).name}"


def _unzstd(blob: bytes, limit: int = MAX_CONTROL_SIZE) -> bytes:
    """Decompress zstd data (what Ubuntu's own packages use) with whatever this system
    has: Python 3.14's module, the ``zstandard`` module, or the ``zstd`` program."""
    try:
        from compression import zstd  # Python 3.14+

        stream = zstd.ZstdDecompressor()
        out = stream.decompress(blob, limit)
        if not stream.eof:
            raise ValueError("zstd data is cut short or unexpectedly large")
        return out
    except ImportError:
        pass
    try:
        import zstandard  # type: ignore[import-not-found]

        return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob)).read(limit)
    except ImportError:
        pass
    if shutil.which("zstd"):
        done = subprocess.run(
            ["zstd", "-dc"], input=blob, capture_output=True, timeout=60, check=False
        )
        if done.returncode != 0:
            raise ValueError(done.stderr.decode("utf-8", "replace").strip() or "zstd failed")
        return done.stdout
    raise BadFileError(
        "Porch can't read this package because this system can't unpack zstd files.",
        "Install the 'zstd' package (or python3-zstandard) and try again.",
    )


def _open_tar(name: str, blob: bytes) -> tarfile.TarFile:
    try:
        if name.endswith(".zst"):
            # tarfile only learned zstd in Python 3.14; Ubuntu and Mint ship older ones.
            return tarfile.open(fileobj=io.BytesIO(_unzstd(blob)), mode="r:")
        return tarfile.open(fileobj=io.BytesIO(blob), mode="r:*")
    except BadFileError:
        raise
    except (
        tarfile.TarError,
        ValueError,
        OSError,
        EOFError,
        subprocess.SubprocessError,
    ) as exc:
        raise BadFileError("This Debian package is damaged.", f"{name}: {exc}") from exc


def read_deb(path: str | os.PathLike) -> DebPackage:
    path = Path(path)
    with reading(path), path.open("rb") as fh:
        # Only the small control archive is read, not the package's files.
        members = read_ar(fh, lambda n: n == "debian-binary" or n.startswith("control.tar"))
    control_name = next((n for n in members if n.startswith("control.tar")), None)
    if "debian-binary" not in members or control_name is None:
        raise BadFileError("This Debian package is damaged.", "missing control archive")
    control = _open_tar(control_name, members[control_name])
    try:
        names = {Path(m.name).name: m for m in control.getmembers() if m.isfile()}
        if "control" not in names:
            raise BadFileError("This Debian package is damaged.", "no control file")
        raw_control = control.extractfile(names["control"]).read(1024 * 1024)
    except (tarfile.TarError, OSError, EOFError, lzma.LZMAError, zlib.error) as exc:
        raise BadFileError("This Debian package is damaged.", f"{control_name}: {exc}") from exc
    fields = parse_control(raw_control.decode("utf-8", "replace"))
    for required in ("Package", "Version", "Architecture"):
        if not fields.get(required):
            raise BadFileError("This Debian package is incomplete.", f"missing {required}")
    summary, description = _description(fields.get("Description", ""))
    try:
        size_kib = int(fields.get("Installed-Size", "0") or 0)
    except ValueError:
        size_kib = 0
    return DebPackage(
        path=str(path),
        package=fields["Package"],
        version=fields["Version"],
        architecture=fields["Architecture"],
        maintainer=fields.get("Maintainer", ""),
        summary=summary,
        description=description,
        homepage=fields.get("Homepage", ""),
        section=fields.get("Section", ""),
        installed_size=size_kib * 1024,
        depends=parse_depends(fields.get("Depends", "")),
        scripts=[s for s in MAINTAINER_SCRIPTS if s in names],
    )


# --- checks ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Compatibility:
    ok: bool
    problems: tuple[str, ...] = ()


def check_compatibility(
    pkg: DebPackage, arch: str | None = None, release: dict[str, str] | None = None
) -> Compatibility:
    problems = []
    arch = arch or dpkg_architecture()
    if pkg.architecture not in ("all", arch):
        problems.append(
            f"This package is for {pkg.architecture} computers, but this one is {arch}. "
            "It won't work here."
        )
    info = release if release is not None else os_release()
    if not is_debian_family(info):
        problems.append(
            "Debian packages are for Debian- and Ubuntu-based systems. "
            f"This computer runs {system_name(info)}."
        )
    return Compatibility(not problems, tuple(problems))


def owner_from_maintainer(maintainer: str) -> str:
    return re.sub(r"\s*<[^>]*>", "", maintainer).strip()


# --- Flathub alternative ------------------------------------------------------------


@dataclass(frozen=True)
class Alternative:
    app_id: str
    name: str
    summary: str = ""

    @property
    def flatpakref_url(self) -> str:
        return f"https://dl.flathub.org/repo/appstream/{self.app_id}.flatpakref"


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def find_flathub_alternative(pkg: DebPackage, search=None) -> Alternative | None:
    """Look for the same app on Flathub (by package name, then by summary words)."""
    from porch.core.appstream import flathub_search

    search = search or flathub_search
    try:
        hits = search(pkg.package)
    except PorchError as exc:
        log.info("flathub search failed: %s", exc)
        return None
    wanted = _norm(pkg.package.removesuffix("-stable").removesuffix("-bin"))
    for hit in hits[:10]:
        app_id = hit.get("app_id") or hit.get("id") or ""
        name = hit.get("name") or ""
        last = app_id.rsplit(".", 1)[-1]
        if wanted and wanted in (_norm(name), _norm(last)):
            return Alternative(app_id, name, hit.get("summary") or "")
    return None
