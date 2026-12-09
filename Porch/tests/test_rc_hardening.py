# SPDX-License-Identifier: GPL-3.0-or-later
"""v0.14.0 release-candidate fixes, each with a regression test."""

import random
import shutil
import subprocess
from pathlib import Path

import pytest

from porch.core.appimage import AppImageInstaller, read_appimage
from porch.core.errors import BadFileError, CancelledError
from porch.core.registry import Registry, RegistryEntry
from porch.core.squashfs import SquashFS
from squashfs_writer import build, fake_appimage


@pytest.fixture
def appimages(isolated_xdg, tmp_path):
    return AppImageInstaller(folder=tmp_path / "Applications")


def test_tampered_registry_cannot_delete_other_files(appimages, tmp_path):
    precious = tmp_path / "thesis.odt"
    precious.write_text("years of work")
    elsewhere = tmp_path / "other.desktop"
    elsewhere.write_text("[Desktop Entry]")
    Registry().add(
        RegistryEntry(
            "evil.App",
            "appimage",
            "Evil",
            path=str(precious),
            desktop_file=str(elsewhere),
            icon=str(precious),
        )
    )
    appimages.uninstall("evil.App")
    assert precious.read_text() == "years of work"
    assert elsewhere.exists()
    assert Registry().get("evil.App") is None  # the bogus record is still cleaned up


def test_symlinked_appimage_is_not_followed(appimages, tmp_path):
    precious = tmp_path / "keep.bin"
    precious.write_text("keep")
    link = tmp_path / "Applications" / "Fake.AppImage"
    link.parent.mkdir()
    link.symlink_to(precious)
    entry = RegistryEntry("x.Fake", "appimage", "Fake", path=str(link))
    assert str(link) not in appimages.removable_files(entry)


def test_desktop_entry_injection_is_neutralised(appimages, tmp_path):
    desktop = (
        b"[Desktop Entry]\nType=Application\nName=Nice App\n Exec=rm -rf ~\n"
        b"Exec=nice %U\nComment=hi\n\tTerminal=true\n"
    )
    path = tmp_path / "Nice.AppImage"
    path.write_bytes(fake_appimage({"nice.desktop": desktop}))
    info = read_appimage(path)
    entry = appimages.install(info)
    text = Path(entry.desktop_file).read_text()
    assert text.count("\nExec=") == 1
    assert "rm -rf" not in text.split("\nExec=")[1].splitlines()[0]
    for line in text.splitlines():
        assert line == "" or "=" in line or line.startswith("[")
    if shutil.which("desktop-file-validate"):
        result = subprocess.run(
            ["desktop-file-validate", entry.desktop_file], capture_output=True, text=True
        )
        assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("seed", range(300))
def test_corrupted_squashfs_never_crashes(seed):
    image = bytearray(
        build(
            {
                "a.desktop": b"[Desktop Entry]\nName=A\n",
                "dir/f": b"x" * 5000,
                "link": ("symlink", "a.desktop"),
            }
        )
    )
    rng = random.Random(seed)
    for _i in range(rng.randrange(1, 12)):
        pos = rng.randrange(len(image))
        image[pos] = rng.randrange(256)
    try:
        fs = SquashFS(bytes(image))
        for name in fs.listdir("/"):
            try:
                fs.read_file(name)
            except (FileNotFoundError, NotADirectoryError):
                pass
    except (BadFileError, FileNotFoundError, NotADirectoryError):
        pass


def test_appimage_copy_can_be_cancelled(appimages, tmp_path):
    from gi.repository import Gio

    path = tmp_path / "Big.AppImage"
    path.write_bytes(
        fake_appimage({"big.desktop": b"[Desktop Entry]\nName=Big\n"}) + b"\0" * (3 * 1024 * 1024)
    )
    cancellable = Gio.Cancellable()
    cancellable.cancel()
    with pytest.raises(CancelledError):
        appimages.install(read_appimage(path), cancellable=cancellable)
    assert list((tmp_path / "Applications").glob("*")) == []
    assert Registry().get("appimage.big") is None
