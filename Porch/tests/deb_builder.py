# SPDX-License-Identifier: GPL-3.0-or-later
"""Build small but real .deb files in Python for tests (no dpkg-deb needed)."""

import io
import tarfile
import time

CONTROL = """Package: {package}
Version: {version}
Architecture: {arch}
Maintainer: Example Devs <devs@example.org>
Installed-Size: 2048
Depends: libc6 (>= 2.34), libgtk-3-0
Section: utils
Homepage: https://example.org
Description: A handy example tool
 This package exists for Porch's tests.
 .
 It has two paragraphs.
"""


def _tar(files: dict[str, bytes], mode: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = int(time.time())
            info.mode = 0o755 if name.endswith(("inst", "rm")) else 0o644
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _ar(members: list[tuple[str, bytes]]) -> bytes:
    out = b"!<arch>\n"
    for name, data in members:
        header = f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode()
        out += header + data + (b"\n" if len(data) % 2 else b"")
    return out


def build_deb(
    package="example-tool", version="1.2.3", arch="amd64", scripts=("postinst",), compression="gz"
) -> bytes:
    control = {"./control": CONTROL.format(package=package, version=version, arch=arch).encode()}
    for script in scripts:
        control[f"./{script}"] = b"#!/bin/sh\nexit 0\n"
    ext = {"gz": "gz", "xz": "xz", "zst": "zst"}[compression]
    data = {
        "./usr/bin/example-tool": b"#!/bin/sh\necho hi\n",
        f"./usr/share/doc/{package}/copyright": b"GPL",
    }
    return _ar(
        [
            ("debian-binary", b"2.0\n"),
            (f"control.tar.{ext}", _tar(control, f"w:{ext}")),
            ("data.tar.xz", _tar(data, "w:xz")),
        ]
    )
