# SPDX-License-Identifier: GPL-3.0-or-later
import os
import subprocess
from pathlib import Path

import pytest

from porch import cli
from porch.core.appimage import (
    AppImageInstaller,
    appimage_type,
    fuse_fix_command,
    fuse_status,
    make_app_id,
    read_appimage,
)
from porch.core.detect import APPIMAGE, detect, load_source
from porch.core.errors import BadFileError
from porch.core.inspect import inspect_file
from porch.core.registry import Registry
from porch.core.shortcuts import add_desktop_shortcut
from porch.core.squashfs import SquashFS
from squashfs_writer import build, fake_appimage

DOWNLOADS = Path(__file__).parent / "fixtures" / "downloads"
METAINFO = b"""<?xml version="1.0"?>
<component type="desktop-application">
  <id>org.example.Notes</id><name>Notes</name><summary>Write things down</summary>
  <developer><name>Example Devs</name></developer>
  <description><p>A notes app.</p></description>
  <releases><release version="2.3.1"/></releases>
</component>"""
DESKTOP = (
    b"[Desktop Entry]\nType=Application\nName=Notes\nExec=notes %U\nIcon=notes\n"
    b"Comment=Write things down\nCategories=Office;\n"
)
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 50


def make_appimage(tmp_path, name="Notes-x86_64.AppImage", marker=b"fusermount3", **extra):
    files = {
        "notes.desktop": DESKTOP,
        "notes.png": PNG,
        ".DirIcon": ("symlink", "notes.png"),
        "AppRun": b"#!/bin/sh\n",
        "usr/share/metainfo/org.example.Notes.appdata.xml": METAINFO,
    }
    files.update(extra)
    path = tmp_path / name
    path.write_bytes(fake_appimage(files, marker))
    return path


# --- squashfs ---------------------------------------------------------------------


def test_squashfs_roundtrip():
    big = os.urandom(300_000)
    fs = SquashFS(
        build(
            {
                "a/b/c.txt": b"hello",
                "big.bin": big,
                "link": ("symlink", "a/b/c.txt"),
                "a/up": ("symlink", "../big.bin"),
            }
        )
    )
    assert fs.listdir("/") == ["a", "big.bin", "link"]
    assert fs.read_file("a/b/c.txt") == b"hello"
    assert fs.read_file("link") == b"hello"
    assert fs.read_file("big.bin") == big
    assert fs.read_file("a/up") == big
    with pytest.raises(FileNotFoundError):
        fs.read_file("nope")


def test_squashfs_rejects_garbage():
    with pytest.raises(BadFileError):
        SquashFS(b"x" * 200)
    with pytest.raises(BadFileError):
        SquashFS(b"hsq")


def test_absolute_symlinks_cannot_escape():
    fs = SquashFS(build({"evil": ("symlink", "/etc/passwd")}))
    with pytest.raises(FileNotFoundError):
        fs.read_file("evil")


# --- reading AppImages -------------------------------------------------------------


def test_appimage_type():
    assert appimage_type(b"\x7fELF\x02\x01\x01\x00AI\x02") == 2
    assert appimage_type(b"\x7fELF\x02\x01\x01\x00AI\x01") == 1
    assert appimage_type(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00") == 0
    assert appimage_type(b"MZ") == 0


def test_read_appimage(tmp_path):
    path = make_appimage(tmp_path)
    assert detect(path) == APPIMAGE
    info = load_source(path)
    assert info.is_appimage and info.type == 2
    assert info.name == "Notes"
    assert info.app_id == "org.example.Notes"
    assert info.version == "2.3.1"
    assert info.icon == PNG and info.icon_ext == ".png"
    assert info.desktop_entry["Categories"] == "Office;"
    assert info.details.developer == "Example Devs"
    assert not info.needs_libfuse2


def test_inspect_appimage(tmp_path):
    report = inspect_file(make_appimage(tmp_path))
    assert report.is_appimage
    assert report.display_name == "Notes"
    assert report.permissions is None
    assert report.icon_data == PNG


def test_type1_and_broken(tmp_path):
    t1 = tmp_path / "Old.AppImage"
    t1.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x01" + b"\0" * 100)
    assert read_appimage(t1).type == 1
    broken = tmp_path / "Broken.AppImage"
    broken.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\0" * 100)
    with pytest.raises(BadFileError, match="damaged"):
        read_appimage(broken)
    other = tmp_path / "x.AppImage"
    other.write_bytes(b"#!/bin/sh\n")
    with pytest.raises(BadFileError):
        read_appimage(other)


def test_quote_exec_arg():
    from porch.core.appimage import quote_exec_arg

    assert quote_exec_arg("/opt/app") == "/opt/app"
    assert quote_exec_arg("/my apps/x") == '"/my apps/x"'
    assert quote_exec_arg('/a"b$c') == '"/a\\\\"b\\\\$c"'


def test_make_app_id():
    assert make_app_id("Notes", "org.example.Notes.desktop") == "org.example.Notes"
    assert make_app_id("My Cool App") == "appimage.My-Cool-App"


# --- FUSE ------------------------------------------------------------------------


def test_fuse_status(tmp_path):
    modern = read_appimage(make_appimage(tmp_path))
    assert fuse_status(modern, which=lambda n: "/usr/bin/" + n).ok
    assert not fuse_status(modern, which=lambda n: None).ok
    old = read_appimage(make_appimage(tmp_path, "Old.AppImage", marker=b"libfuse.so.2"))
    assert old.needs_libfuse2
    assert fuse_status(old, find_library=lambda n: "libfuse.so.2").ok
    missing = fuse_status(old, find_library=lambda n: None)
    assert not missing.ok and "FUSE 2" in missing.message


@pytest.mark.parametrize(
    "release, expected",
    [
        (
            {
                "ID": "linuxmint",
                "ID_LIKE": "ubuntu debian",
                "VERSION_ID": "22.1",
                "UBUNTU_CODENAME": "noble",
            },
            "sudo apt install libfuse2t64",
        ),
        (
            {
                "ID": "linuxmint",
                "ID_LIKE": "ubuntu debian",
                "VERSION_ID": "21.3",
                "UBUNTU_CODENAME": "jammy",
            },
            "sudo apt install libfuse2",
        ),
        (
            {
                "ID": "zorin",
                "ID_LIKE": "ubuntu debian",
                "VERSION_ID": "18",
                "UBUNTU_CODENAME": "noble",
            },
            "sudo apt install libfuse2t64",
        ),
        (
            # Ubuntu 22.04 still calls it libfuse2 (1.0 wrongly said libfuse2t64).
            {
                "ID": "ubuntu",
                "ID_LIKE": "debian",
                "VERSION_ID": "22.04",
                "VERSION_CODENAME": "jammy",
            },
            "sudo apt install libfuse2",
        ),
        (
            {
                "ID": "ubuntu",
                "ID_LIKE": "debian",
                "VERSION_ID": "26.04",
                "VERSION_CODENAME": "resolute",
            },
            "sudo apt install libfuse2t64",
        ),
        ({"ID": "debian", "VERSION_ID": "12"}, "sudo apt install libfuse2"),
        ({"ID": "debian", "VERSION_ID": "13"}, "sudo apt install libfuse2t64"),
        (  # LMDE 6 is Debian 12 underneath, whatever its own version number says
            {
                "ID": "linuxmint",
                "ID_LIKE": "debian",
                "VERSION_ID": "6",
                "DEBIAN_CODENAME": "bookworm",
            },
            "sudo apt install libfuse2",
        ),
        (
            {
                "ID": "linuxmint",
                "ID_LIKE": "debian",
                "VERSION_ID": "7",
                "DEBIAN_CODENAME": "trixie",
            },
            "sudo apt install libfuse2t64",
        ),
        ({"ID": "fedora", "VERSION_ID": "41"}, "sudo dnf install fuse-libs"),
        ({"ID": "cachyos", "ID_LIKE": "arch"}, "sudo pacman -S fuse2"),
        ({"ID": "plan9"}, ""),
    ],
)
def test_fuse_fix_command(release, expected):
    assert fuse_fix_command(release) == expected


# --- installing --------------------------------------------------------------------


@pytest.fixture
def appimages(isolated_xdg, tmp_path):
    return AppImageInstaller(folder=tmp_path / "My Apps")


def test_install_and_uninstall(appimages, tmp_path):
    info = read_appimage(make_appimage(tmp_path))
    steps = []
    entry = appimages.install(info, progress=lambda f, t: steps.append(f))
    target = Path(entry.path)
    assert target.parent == tmp_path / "My Apps"
    assert target.name == "Notes-2.3.1.AppImage"
    assert os.access(target, os.X_OK)
    desktop = Path(entry.desktop_file).read_text()
    assert f'Exec="{target}" %U' in desktop  # quoted: the folder has a space
    assert "Categories=Office;" in desktop
    assert Path(entry.icon).read_bytes() == PNG
    assert steps[-1] == 1.0
    assert Registry().get("org.example.Notes").kind == "appimage"
    if subprocess.run(["which", "desktop-file-validate"], capture_output=True).returncode == 0:
        result = subprocess.run(
            ["desktop-file-validate", entry.desktop_file], capture_output=True, text=True
        )
        assert result.returncode == 0, result.stdout

    shortcut = add_desktop_shortcut(Path(entry.desktop_file))
    appimages.uninstall("org.example.Notes")
    assert not target.exists()
    assert not Path(entry.desktop_file).exists()
    assert not shortcut.exists()
    assert not Path(entry.icon).exists()
    assert Registry().get("org.example.Notes") is None


def test_version_cannot_move_the_installed_file(appimages, tmp_path):
    """The version comes from inside the AppImage; it must not be usable as a path."""
    desktop = DESKTOP + b"X-AppImage-Version=../../../escaped/1.0\n"
    info = read_appimage(make_appimage(tmp_path, **{"notes.desktop": desktop}))
    assert info.version == "../../../escaped/1.0"
    entry = appimages.install(info)
    assert Path(entry.path).parent == tmp_path / "My Apps"
    assert "/" not in Path(entry.path).name and ".." not in Path(entry.path).name
    assert not (tmp_path / "escaped").exists()


def test_decompression_is_bounded():
    """A small block must not be able to unpack into gigabytes of memory."""
    import lzma
    import zlib

    from porch.core import squashfs

    bomb = b"\0" * 20_000_000
    with pytest.raises(ValueError):
        squashfs._gzip_decompress(zlib.compress(bomb), 131072)
    with pytest.raises(ValueError):
        squashfs._xz_decompress(lzma.compress(bomb), 131072)
    assert squashfs._gzip_decompress(zlib.compress(b"abc"), 131072) == b"abc"
    assert squashfs._xz_decompress(lzma.compress(b"abc"), 131072) == b"abc"
    try:
        from compression import zstd
    except ImportError:
        return
    with pytest.raises(ValueError):
        squashfs._zstd_decompress(zstd.compress(bomb), 131072)
    assert squashfs._zstd_decompress(zstd.compress(b"abc"), 131072) == b"abc"


def test_absurd_block_size_is_refused():
    import struct

    image = bytearray(build({"a": b"x"}))
    struct.pack_into("<I", image, 12, 0x7FFFFFFF)  # block_size field of the superblock
    with pytest.raises(BadFileError):
        SquashFS(bytes(image))


def test_no_fuse_mode(appimages, tmp_path):
    entry = appimages.install(read_appimage(make_appimage(tmp_path)), no_fuse=True)
    assert "env APPIMAGE_EXTRACT_AND_RUN=1" in Path(entry.desktop_file).read_text()


def test_update_replaces_old_file(appimages, tmp_path):
    first = appimages.install(read_appimage(make_appimage(tmp_path)))
    newer_meta = METAINFO.replace(b"2.3.1", b"2.4.0")
    newer = make_appimage(
        tmp_path,
        "Notes-new.AppImage",
        **{"usr/share/metainfo/org.example.Notes.appdata.xml": newer_meta},
    )
    second = appimages.install(read_appimage(newer))
    assert not Path(first.path).exists()
    assert Path(second.path).name == "Notes-2.4.0.AppImage"


def test_cli_install_and_remove_appimage(isolated_xdg, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PORCH_APPIMAGE_DIR", str(tmp_path / "Applications"))
    path = make_appimage(tmp_path)
    assert cli.main(["install", "-y", str(path)]) == 0
    out = capsys.readouterr().out
    assert "NOT sandboxed" in out and "is installed" in out
    assert cli.main(["install", "-y", str(path)]) == 0
    assert "already installed" in capsys.readouterr().out
    assert cli.main(["remove", "-y", "org.example.Notes"]) == 0
    assert "file, menu entry and icon" in capsys.readouterr().out


def test_cli_appimage_needs_consent(isolated_xdg, tmp_path, monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert cli.main(["install", str(make_appimage(tmp_path))]) == 1


REAL = DOWNLOADS / "appimagetool-x86_64.AppImage"


@pytest.mark.skipif(not REAL.exists(), reason="run scripts/fetch_test_appimages.sh first")
def test_real_appimage_is_read_without_running_it():
    info = read_appimage(REAL)
    assert info.name == "appimagetool"
    assert info.icon.startswith(b"\x89PNG")
    assert info.desktop_entry.get("Categories") == "Development;"
