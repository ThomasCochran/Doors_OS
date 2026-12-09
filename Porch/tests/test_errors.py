# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from porch.core.errors import (
    FLATPAK_DOMAIN,
    FLATPAK_MESSAGES,
    GIO_DOMAIN,
    NETWORK_MESSAGE,
    AlreadyInstalledError,
    CancelledError,
    PorchError,
    explain_error,
    from_glib,
)


@pytest.mark.parametrize("code", sorted(FLATPAK_MESSAGES))
def test_every_flatpak_code_has_plain_text(code):
    err = explain_error(FLATPAK_DOMAIN, code, "technical text")
    assert err.message == FLATPAK_MESSAGES[code][0]
    assert "technical text" in err.details
    assert "flatpak" not in err.message.lower() or code in (6, 13)


def test_specific_classes():
    assert isinstance(explain_error(FLATPAK_DOMAIN, 0, "x"), AlreadyInstalledError)
    assert isinstance(explain_error(FLATPAK_DOMAIN, 4, "Aborted by user"), CancelledError)
    assert isinstance(explain_error(GIO_DOMAIN, 19, "Operation was cancelled"), CancelledError)


@pytest.mark.parametrize(
    "message",
    [
        "While fetching https://dl.flathub.org/repo/summary: Could not resolve hostname",
        "Timeout was reached",
        "Failed to connect to dl.flathub.org port 443: Network is unreachable",
    ],
)
def test_network_errors(message):
    assert explain_error("g-io-error-quark", 0, message).message == NETWORK_MESSAGE


def test_disk_full():
    assert "disk space" in explain_error("g-io-error-quark", 0, "No space left on device").message


def test_gpg():
    assert "trusted" in explain_error("ostree", 3, "GPG signatures found, but none trusted").message


def test_unknown_error():
    err = explain_error("mystery", 42, "kaboom")
    assert err.message == "Something went wrong while installing."
    assert "kaboom" in err.details


def test_from_glib_like_object():
    class FakeGError(Exception):
        domain, code, message = FLATPAK_DOMAIN, 18, "out of space"

    assert "disk space" in from_glib(FakeGError()).message
    original = PorchError("hi")
    assert from_glib(original) is original
