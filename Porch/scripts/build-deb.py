#!/usr/bin/env python3
"""Build a binary porch_<version>_all.deb from a Meson install (no dpkg needed).

    meson setup build --prefix=/usr && meson install -C build --destdir "$PWD/destdir"
    scripts/build-deb.py destdir dist/

For the official PPA use packaging/debian/ with dpkg-buildpackage/debuild instead;
this script exists so a test .deb can be made (and checked) on any distribution.
"""

import gzip
import io
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from porch import __version__  # noqa: E402

DEPENDS = (
    "python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-flatpak-1.0, "
    "flatpak, xdg-utils"
)


def collect(destdir: Path) -> dict[str, tuple[bytes, int]]:
    files = {}
    for path in sorted(destdir.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(destdir).as_posix()
        # Debian keeps Python modules in /usr/lib/python3/dist-packages.
        if "/site-packages/" in rel:
            rel = "usr/lib/python3/dist-packages/" + rel.split("/site-packages/", 1)[1]
        data = path.read_bytes()
        if rel == "usr/bin/porch":
            lines = data.decode().splitlines()
            lines[0] = "#!/usr/bin/python3"
            lines = [line for line in lines if not line.startswith("sys.path.insert")]
            data = ("\n".join(lines) + "\n").encode()
        mode = 0o755 if rel.startswith("usr/bin/") else 0o644
        files[rel] = (data, mode)
    doc = "usr/share/doc/porch/copyright"
    files[doc] = ((ROOT / "packaging/debian/copyright").read_bytes(), 0o644)
    files["usr/share/doc/porch/changelog.gz"] = (
        gzip.compress((ROOT / "CHANGELOG.md").read_bytes(), mtime=0),
        0o644,
    )
    return files


def tar_bytes(entries: dict[str, tuple[bytes, int]], dirs: bool = True) -> bytes:
    buf = io.BytesIO()
    now = int(time.time())
    with tarfile.open(fileobj=buf, mode="w:xz", format=tarfile.GNU_FORMAT) as tar:
        seen = set()
        for name in sorted(entries):
            if dirs:
                parts = name.split("/")[:-1]
                for i in range(1, len(parts) + 1):
                    d = "./" + "/".join(parts[:i])
                    if d not in seen:
                        seen.add(d)
                        info = tarfile.TarInfo(d)
                        info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, now
                        info.uname = info.gname = "root"
                        tar.addfile(info)
            data, mode = entries[name]
            info = tarfile.TarInfo("./" + name)
            info.size, info.mode, info.mtime = len(data), mode, now
            info.uname = info.gname = "root"
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def ar(members: list[tuple[str, bytes]]) -> bytes:
    out = b"!<arch>\n"
    for name, data in members:
        out += (
            f"{name:<16}{int(time.time()):<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode()
            + data
            + (b"\n" if len(data) % 2 else b"")
        )
    return out


def main() -> None:
    destdir, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    files = collect(destdir)
    size_kib = sum(len(d) for d, _m in files.values()) // 1024 + 1
    control = f"""Package: porch
Version: {__version__}-1
Architecture: all
Maintainer: DarkTardigrade <darktardigrade@users.noreply.github.com>
Installed-Size: {size_kib}
Depends: {DEPENDS}
Recommends: packagekit, desktop-file-utils
Suggests: libfuse2t64 | libfuse2
Section: admin
Priority: optional
Homepage: https://github.com/DarkTardigrade/porch
Description: friendly step-by-step installer for Linux apps
 Porch opens downloaded app files (.flatpakref, .flatpak, AppImage, .deb) and
 walks you through what you're getting and what it can access, then installs it.
"""
    postinst = (
        b"#!/bin/sh\nset -e\nif command -v update-desktop-database >/dev/null; then\n"
        b"  update-desktop-database -q /usr/share/applications || true\nfi\n"
    )
    control_tar = tar_bytes(
        {"control": (control.encode(), 0o644), "postinst": (postinst, 0o755)}, dirs=False
    )
    deb = ar(
        [
            ("debian-binary", b"2.0\n"),
            ("control.tar.xz", control_tar),
            ("data.tar.xz", tar_bytes(files)),
        ]
    )
    outdir.mkdir(parents=True, exist_ok=True)
    target = outdir / f"porch_{__version__}-1_all.deb"
    target.write_bytes(deb)
    print(target)


if __name__ == "__main__":
    main()
