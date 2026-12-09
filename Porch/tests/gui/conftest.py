# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI tests run headless under GTK's Broadway backend (see scripts/smoke_test.sh).

They are skipped unless PORCH_GUI_TESTS=1, so a plain ``pytest`` never opens
windows on your desktop.
"""

import os
import time

import pytest

if os.environ.get("PORCH_GUI_TESTS") != "1":
    pytest.skip(
        "set PORCH_GUI_TESTS=1 (smoke_test.sh runs these under Broadway)", allow_module_level=True
    )

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

Adw.init()


def pump(seconds: float = 0.05) -> None:
    """Let GTK process events for a little while."""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def wait_for(condition, timeout: float = 10.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        pump(0.02)
    return condition()


@pytest.fixture
def pump_fn():
    return pump
