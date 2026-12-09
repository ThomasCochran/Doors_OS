# SPDX-License-Identifier: GPL-3.0-or-later
"""A REAL install through the wizard, into a throw-away installation folder.

Needs PORCH_GUI_TESTS=1 and PORCH_LIVE_TESTS=1. Installs the ≈4 KB
``org.gtk.Gtk3theme.Adwaita-dark`` runtime from Flathub.
"""

import os

import pytest
from tests.gui.conftest import wait_for

from conftest import FIXTURES
from porch.core.installer import FlatpakInstaller
from porch.gui import window as window_mod
from porch.gui.window import InstallWindow

pytestmark = pytest.mark.skipif(
    os.environ.get("PORCH_LIVE_TESTS") != "1", reason="set PORCH_LIVE_TESTS=1"
)


def test_real_install_through_the_wizard(tmp_path, monkeypatch):
    calc = (FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref").read_text()
    tiny = tmp_path / "tiny.flatpakref"
    tiny.write_text(
        calc.replace("Name=org.gnome.Calculator", "Name=org.gtk.Gtk3theme.Adwaita-dark")
        .replace("Branch=stable", "Branch=3.22")
        .replace("IsRuntime=false", "IsRuntime=true")
    )
    asked = []

    def yes(parent, heading, body, yes_label, on_answer, **kw):
        asked.append(heading)
        on_answer(True)

    monkeypatch.setattr(window_mod, "confirm", yes)
    installer = FlatpakInstaller(path=tmp_path / "installation")
    win = InstallWindow(None, path=str(tiny), installer=installer)
    win.present()
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "wizard", 30)
    assert wait_for(lambda: win.plan is not None, 60)
    assert [op.name for op in win.plan.ops] == ["org.gtk.Gtk3theme.Adwaita-dark"]
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: win.wizard.current is win.finished, 120), (
        win.error_view.message.get_label()
    )
    assert asked == ["Add the source “flathub”?"]
    assert installer.find_installed("org.gtk.Gtk3theme.Adwaita-dark")
    win.close()
