# SPDX-License-Identifier: GPL-3.0-or-later
import shutil

import pytest

from conftest import FIXTURES
from porch import cli
from porch.core import integration
from porch.core.bundle import load_bundle
from porch.core.detect import FLATPAK_BUNDLE, FLATPAKREF, UNKNOWN, detect, load_source
from porch.core.errors import BadFileError
from porch.core.inspect import inspect_file

pytest.importorskip("gi")

UNSIGNED = FIXTURES / "bundle" / "adwaita-dark-unsigned.flatpak"
SIGNED = FIXTURES / "bundle" / "adwaita-dark-signed.flatpak"
CALC = FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref"


def test_detect(tmp_path):
    assert detect(CALC) == FLATPAKREF
    assert detect(UNSIGNED) == FLATPAK_BUNDLE
    renamed = tmp_path / "download"
    shutil.copy(CALC, renamed)
    assert detect(renamed) == FLATPAKREF  # sniffed from the content, not the name
    other = tmp_path / "notes.txt"
    other.write_text("hello")
    assert detect(other) == UNKNOWN
    with pytest.raises(BadFileError, match="doesn't know how to install"):
        load_source(other)


def test_load_unsigned_bundle():
    bundle = load_bundle(UNSIGNED)
    assert bundle.name == "org.gtk.Gtk3theme.Adwaita-dark"
    assert bundle.branch == "3.22"
    assert bundle.is_runtime and bundle.is_bundle
    assert not bundle.signed
    assert bundle.origin == "https://dl.flathub.org/repo/"
    assert bundle.ref_string.startswith("runtime/org.gtk.Gtk3theme.Adwaita-dark/")
    assert not bundle.is_flathub  # a bundle's claimed origin is never trusted
    assert "says it's from dl.flathub.org" in bundle.source_label


def test_signed_bundle():
    assert load_bundle(SIGNED).signed


def test_broken_bundle(tmp_path):
    bad = tmp_path / "broken.flatpak"
    bad.write_bytes(b"\x00" * 100)
    with pytest.raises(BadFileError, match="damaged"):
        load_bundle(bad)


def test_inspect_bundle_needs_no_network():
    report = inspect_file(UNSIGNED)  # would fail loudly if it tried the network in CI
    assert report.is_bundle and report.unsigned_bundle
    assert report.metadata is not None
    assert report.permissions == []
    assert report.ref_info.installed_size > 0
    assert report.details.verified is False


def test_cli_inspect_bundle(capsys):
    assert cli.main(["inspect", str(UNSIGNED)]) == 0
    out = capsys.readouterr().out
    assert "org.gtk.Gtk3theme.Adwaita-dark" in out
    assert "the file adwaita-dark-unsigned.flatpak" in out


def test_cli_install_unsigned_bundle_needs_consent(monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # no terminal → safe default "no"
    assert cli.main(["install", str(UNSIGNED)]) == 1
    assert "isn't signed" in capsys.readouterr().out


# --- desktop integration ----------------------------------------------------


def test_desktop_entry_and_mime_types():
    types = integration.handled_mime_types(debian=False)
    assert types[:4] == [
        "application/vnd.flatpak.ref",
        "application/vnd.flatpak",
        "application/vnd.appimage",
        "application/x-iso9660-appimage",
    ]
    assert "application/x-ms-dos-executable" in types and "application/x-msi" in types
    assert "application/vnd.debian.binary-package" not in types
    assert (
        integration.handled_mime_types(debian=True)[-1] == "application/vnd.debian.binary-package"
    )
    entry = integration.desktop_entry()
    assert "Exec=" in entry and "%U" in entry
    assert "MimeType=application/vnd.flatpak.ref;application/vnd.flatpak;" in entry


@pytest.mark.skipif(not shutil.which("desktop-file-validate"), reason="no desktop-file-utils")
def test_desktop_file_is_valid(tmp_path):
    import subprocess

    path = tmp_path / integration.DESKTOP_FILE
    path.write_text(integration.desktop_entry())
    result = subprocess.run(["desktop-file-validate", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(not shutil.which("xdg-mime"), reason="no xdg-utils")
def test_integrate_sets_default_in_sandboxed_home(isolated_xdg, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "X-Generic")
    monkeypatch.setenv("XDG_DATA_DIRS", str(isolated_xdg / "data"))
    monkeypatch.setenv("HOME", str(isolated_xdg))
    assert cli.main(["integrate"]) == 0
    assert (isolated_xdg / "data" / "applications" / integration.DESKTOP_FILE).exists()
    assert integration.current_default("application/vnd.flatpak.ref") == integration.DESKTOP_FILE
    assert cli.main(["integrate", "--undo"]) == 0
    assert not (isolated_xdg / "data" / "applications" / integration.DESKTOP_FILE).exists()
