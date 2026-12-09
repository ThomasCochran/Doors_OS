# SPDX-License-Identifier: GPL-3.0-or-later
import struct

import pytest

from porch import cli
from porch.core.detect import WINDOWS, detect, load_source
from porch.core.download import fetch_flatpakref, flathub_ref_url
from porch.core.errors import BadFileError
from porch.core.windows import (
    WindowsProgram,
    load_alternatives,
    normalize,
    read_version_info,
    suggest,
    validate_alternatives,
)


def version_block(**values) -> bytes:
    """A minimal VS_VERSIONINFO-like String table, like PE resources contain."""
    out = "StringFileInfo".encode("utf-16-le") + b"\0\0"
    for key, value in values.items():
        k = key.encode("utf-16-le") + b"\0\0"
        while len(out + struct.pack("<HHH", 0, 0, 1) + k) % 4:
            k += b"\0"
        out += struct.pack("<HHH", 0, len(value), 1) + k + value.encode("utf-16-le") + b"\0\0"
        while len(out) % 4:
            out += b"\0"
    return out


def make_exe(tmp_path, name, **values):
    path = tmp_path / name
    path.write_bytes(b"MZ\x90\0" + b"\0" * 60 + b"PE\0\0" + b"\0" * 200 + version_block(**values))
    return path


@pytest.mark.parametrize(
    "filename, expected",
    [
        ("Firefox Setup 131.0.3.exe", "firefox"),
        ("vlc-3.0.21-win64.exe", "vlc"),
        ("SpotifySetup.exe", "spotify"),
        ("npp.8.6.Installer.x64.exe", "notepadpp"),
        ("7z2408-x64.exe", "7zip"),
        ("OfficeSetup.exe", "office"),
        ("VSCodeUserSetup-x64-1.95.exe", "vscode"),
        ("obs-studio-30.2-Windows-Installer.exe", "obs"),
        ("EpicInstaller-15.17.1.msi", "epic"),
        ("tsetup-x64.5.6.exe", "telegram"),
        ("Steam Setup.exe", "steam"),
        ("random-tool.exe", ""),
        ("PasswordManager.exe", ""),
    ],
)
def test_matching_by_file_name(filename, expected):
    assert suggest(WindowsProgram(filename, "exe")).entry_id == expected


def test_version_info_wins_over_file_name(tmp_path):
    path = make_exe(
        tmp_path,
        "setup.exe",
        ProductName="Mozilla Firefox",
        CompanyName="Mozilla Corporation",
        ProductVersion="131.0.3",
    )
    assert detect(path) == WINDOWS
    program = load_source(path)
    assert program.product_name == "Mozilla Firefox"
    assert program.company == "Mozilla Corporation"
    assert program.version == "131.0.3"
    assert suggest(program).native.flathub == "org.mozilla.firefox"


def test_read_version_info_handles_garbage():
    assert read_version_info(b"\0" * 100) == {}
    assert read_version_info(b"S\0t\0r\0" * 50) == {}


def test_msi_and_not_windows(tmp_path):
    msi = tmp_path / "zoom_x64.msi"
    msi.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 100)
    program = load_source(msi)
    assert program.kind == "msi" and suggest(program).native.flathub == "us.zoom.Zoom"
    fake = tmp_path / "fake.exe"
    fake.write_bytes(b"just text")
    with pytest.raises(BadFileError):
        load_source(fake)


def test_normalize():
    assert normalize("Firefox Setup 131.0.3.exe") == "firefox"
    assert normalize("vlc-3.0.21-win64.exe") == "vlc"


def test_contributed_list_is_valid():
    apps = load_alternatives()
    assert len(apps) >= 30
    assert validate_alternatives(apps) == []


def test_validator_catches_mistakes():
    bad = [
        {"id": "x", "windows_name": "X", "match": ["x"]},
        {"id": "y", "windows_name": "Y", "match": ["y"], "native": {"flathub": "nope"}},
    ]
    problems = validate_alternatives(bad)
    assert any("needs a native app" in p for p in problems)
    assert any("bad Flathub id" in p for p in problems)


def test_cli_inspect_and_install_windows(tmp_path, capsys):
    path = make_exe(tmp_path, "ChromeSetup.exe")
    assert cli.main(["inspect", str(path)]) == 0
    out = capsys.readouterr().out
    assert "is a Windows program" in out and "com.google.Chrome" in out
    assert "Bottles" in out and "won't" not in out.split("Note:")[0]
    assert cli.main(["install", str(path)]) == 1


def test_fetch_flatpakref(isolated_xdg):
    from conftest import FIXTURES

    data = (FIXTURES / "flatpakref" / "org.videolan.VLC.flatpakref").read_bytes()
    path = fetch_flatpakref(flathub_ref_url("org.videolan.VLC"), fetch=lambda url: data)
    assert path.read_bytes() == data and str(isolated_xdg) in str(path)
    with pytest.raises(BadFileError):
        fetch_flatpakref("https://example.org/evil.sh", fetch=lambda url: b"x")
    with pytest.raises(BadFileError):
        fetch_flatpakref("https://example.org/a.flatpakref", fetch=lambda url: b"<html>")
