# SPDX-License-Identifier: GPL-3.0-or-later
"""Mock-based tests for every failure case Porch must handle gracefully."""

import contextlib
import random

import pytest

from porch.core import preflight
from porch.core.errors import BadFileError, PorchError
from porch.core.installer import InstallState
from porch.core.log import log_file, setup_logging
from porch.core.preflight import (
    NotEnoughSpaceError,
    OfflineError,
    check_disk_space,
    classify_existing,
    existing_folder,
    flathub_configured,
    require_online,
)
from porch.core.versions import compare_versions


@pytest.mark.parametrize(
    "a, b, expected",
    [
        ("1.0", "1.0", 0),
        ("1.10", "1.9", 1),
        ("2.0", "2.0beta", 1),
        ("2.0rc1", "2.0", -1),
        ("2.0.1", "2.0", 1),
        ("v3", "3", 0),
        ("1.2.3", "1.2.10", -1),
        ("144.0", "143.0.4", 1),
        ("1.0~beta", "1.0", -1),
    ],
)
def test_compare_versions(a, b, expected):
    assert compare_versions(a, b) == expected


# --- offline -------------------------------------------------------------------


def test_offline_is_a_friendly_error():
    with pytest.raises(OfflineError) as info:
        require_online("https://dl.flathub.org/repo/", online=lambda url: False)
    assert info.value.message == "You're not connected to the internet."


def test_unreachable_host_counts_as_offline():
    assert preflight.is_online("http://127.0.0.1:9/", timeout=2) is False


def test_reachable_host_counts_as_online_even_if_network_monitor_says_no(monkeypatch):
    """VMs: NetworkMonitor reports no network, but the request works, so we're online."""
    import http.server
    import threading

    try:
        from gi.repository import Gio

        class NoNetwork:
            def get_network_available(self):
                return False

        monkeypatch.setattr(Gio.NetworkMonitor, "get_default", staticmethod(NoNetwork))
    except ImportError:
        pass

    class Quiet(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        assert preflight.is_online(url, timeout=2) is True
    finally:
        server.shutdown()


# --- disk space ----------------------------------------------------------------


def test_enough_space():
    check_disk_space(1_000, preflight.Path("/"), free=lambda p: 10**12)


def test_not_enough_space():
    with pytest.raises(NotEnoughSpaceError) as info:
        check_disk_space(5 * 10**9, preflight.Path("/"), free=lambda p: 10**9)
    assert "enough free disk space" in info.value.message
    assert "1.0 GB is free" in info.value.details


def test_existing_folder(tmp_path):
    assert existing_folder(tmp_path / "a" / "b" / "c") == tmp_path


# --- already installed / downgrade ---------------------------------------------


@pytest.mark.parametrize(
    "state, file_version, bundle, status",
    [
        (InstallState(False), "", False, "not-installed"),
        (InstallState(True, version="1.0", update_available=False), "", False, "up-to-date"),
        (InstallState(True, version="1.0", update_available=True), "", False, "update-available"),
        (InstallState(True, version="1.0", update_available=None), "", False, "unknown"),
        (InstallState(True, version="2.0"), "1.5", True, "older-file"),
        (InstallState(True, version="2.0"), "2.1", True, "update-available"),
        (InstallState(True, version="2.0"), "2.0", True, "up-to-date"),
    ],
)
def test_classify_existing(state, file_version, bundle, status):
    assert classify_existing(state, file_version, bundle).status == status


# --- Flathub configured? ---------------------------------------------------------


class FakeRemote:
    def __init__(self, url, disabled=False):
        self.url, self.disabled = url, disabled

    def get_url(self):
        return self.url

    def get_disabled(self):
        return self.disabled


class FakeInstallation:
    def __init__(self, remotes):
        self.remotes = remotes

    def list_remotes(self, _cancellable):
        return self.remotes


class FakeInstaller:
    def __init__(self, remotes):
        self.installation = FakeInstallation(remotes)


def test_flathub_configured():
    pytest.importorskip("gi")
    assert flathub_configured(FakeInstaller([FakeRemote("https://dl.flathub.org/repo/")]))
    assert not flathub_configured(FakeInstaller([]))
    assert not flathub_configured(
        FakeInstaller([FakeRemote("https://dl.flathub.org/repo/", disabled=True)])
    )
    assert not flathub_configured(FakeInstaller([FakeRemote("https://example.org/repo/")]))
    assert not flathub_configured(FakeInstaller([FakeRemote("https://example.org/flathub.org/")]))


# --- broken files never crash ----------------------------------------------------


@pytest.mark.parametrize("seed", range(40))
def test_random_garbage_never_crashes(tmp_path, seed):
    from porch.core.detect import load_source
    from porch.core.flatpakref import parse_flatpakref
    from porch.core.metadata import parse_metadata

    rng = random.Random(seed)
    junk = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 2000)))
    if seed % 3 == 0:
        junk = b"[Flatpak Ref]\n" + junk
    for parse in (parse_flatpakref, parse_metadata):
        with contextlib.suppress(PorchError):
            parse(junk)
    for suffix in (".flatpakref", ".flatpak", ".bin"):
        path = tmp_path / f"junk{seed}{suffix}"
        path.write_bytes(junk)
        with contextlib.suppress(BadFileError, PorchError):
            load_source(path)


# --- logging -------------------------------------------------------------------


def test_logging_goes_to_state_dir(isolated_xdg):
    path = setup_logging(debug=True)
    import logging

    logging.getLogger("porch.test").info("hello log")
    for handler in logging.getLogger("porch").handlers:
        handler.flush()
    assert path == log_file()
    assert str(isolated_xdg) in str(path)
    assert "hello log" in path.read_text()


def test_cli_debug_flag(capsys):
    from porch import cli

    assert cli.main(["--debug", "inspect", "--offline", "nope.flatpakref"]) == 1
    assert "porch[DEBUG]" in capsys.readouterr().err


# --- end of life -----------------------------------------------------------------


def test_eol_warnings():
    from conftest import FIXTURES
    from porch.core.flatpak_backend import RemoteRefInfo
    from porch.core.flatpakref import load_flatpakref
    from porch.core.inspect import inspect_ref
    from porch.core.metadata import parse_metadata

    ref = load_flatpakref(FIXTURES / "flatpakref" / "org.gimp.GIMP.flatpakref")
    report = inspect_ref(ref, online=False)
    assert report.eol_warnings == []
    report.metadata = parse_metadata(
        (FIXTURES / "metadata" / "org.gimp.GIMP.metadata").read_bytes()
    )
    report.runtime_info = RemoteRefInfo(eol="Use the 49 runtime")
    report.ref_info = RemoteRefInfo(eol="Superseded by org.gimp.GIMP3")
    warnings = report.eol_warnings
    assert len(warnings) == 2
    assert "no longer looked after" in warnings[0]
    assert "security updates" in warnings[1]


def test_is_online_never_raises_for_an_empty_url(monkeypatch):
    from porch.core import preflight

    asked = []

    def fake_urlopen(request, timeout):
        asked.append(request.full_url)
        raise preflight.urllib.error.URLError("offline")

    monkeypatch.setattr(preflight.urllib.request, "urlopen", fake_urlopen)
    assert preflight.is_online("") is False
    assert asked == [preflight.FLATHUB_REPO_URL]
    assert preflight.is_online("not a url") is True  # nothing to check, don't block
