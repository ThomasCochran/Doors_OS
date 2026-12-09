# SPDX-License-Identifier: GPL-3.0-or-later
"""Real install/remove against Flathub, into a throw-away installation folder.

Uses the tiny ``org.gtk.Gtk3theme.Adwaita-dark`` runtime (≈4 KB), so the
whole test downloads almost nothing. The user's real Flatpak installation
is never touched. Opt-in: PORCH_LIVE_TESTS=1.
"""

import os

import pytest

from conftest import FIXTURES
from porch.core.errors import CancelledError, PorchError
from porch.core.flatpakref import load_flatpakref, parse_flatpakref
from porch.core.installer import Callbacks, FlatpakInstaller

pytestmark = [
    pytest.mark.network,
    pytest.mark.flatpak,
    pytest.mark.skipif(os.environ.get("PORCH_LIVE_TESTS") != "1", reason="set PORCH_LIVE_TESTS=1"),
]

TINY = "org.gtk.Gtk3theme.Adwaita-dark"


@pytest.fixture
def tiny_ref():
    calc = (FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref").read_text()
    lines = []
    for line in calc.splitlines():
        key = line.split("=", 1)[0]
        if key == "Name":
            line = f"Name={TINY}"
        elif key == "Branch":
            line = "Branch=3.22"
        elif key == "IsRuntime":
            line = "IsRuntime=true"
        lines.append(line)
    return parse_flatpakref("\n".join(lines) + "\n")


@pytest.fixture
def installer(tmp_path):
    return FlatpakInstaller(path=tmp_path / "installation")


def remotes(installer):
    return [r.get_name() for r in installer.installation.list_remotes()]


def test_refusing_the_remote_stops_cleanly(installer, tiny_ref):
    with pytest.raises(CancelledError, match="wasn't added"):
        installer.install(tiny_ref, Callbacks(confirm_remote=lambda r: False))
    assert remotes(installer) == []


def test_declining_the_plan_cleans_up_the_new_remote(installer, tiny_ref):
    seen = {}

    def confirm_plan(plan):
        seen["plan"] = plan
        return False

    with pytest.raises(CancelledError):
        installer.install(
            tiny_ref, Callbacks(confirm_remote=lambda r: True, confirm_plan=confirm_plan)
        )
    assert [op.name for op in seen["plan"].ops] == [TINY]
    assert seen["plan"].download_size > 0
    assert remotes(installer) == []


def test_install_state_and_remove(installer, tiny_ref):
    progress = []
    plan = installer.install(
        tiny_ref, Callbacks(confirm_remote=lambda r: True, progress=progress.append)
    )
    assert plan.ops[0].action == "install"
    assert progress and progress[-1].fraction == 1.0
    assert remotes(installer) == ["flathub"]

    state = installer.state(tiny_ref)
    assert state.installed and state.origin == "flathub"
    assert state.update_available is False

    with pytest.raises(PorchError, match="already installed"):
        installer.install(tiny_ref, Callbacks(confirm_remote=lambda r: True))

    installer.remove(TINY, Callbacks())
    assert not installer.state(tiny_ref).installed
    with pytest.raises(PorchError, match="isn't installed"):
        installer.remove(TINY, Callbacks())


def test_remove_refs_removes_runtimes(installer, tiny_ref):
    """What ``porch cleanup`` and the uninstall wizard's "Remove Them" button call."""
    installer.install(tiny_ref, Callbacks(confirm_remote=lambda r: True))
    assert installer.state(tiny_ref).installed
    plan = installer.remove_refs([tiny_ref.ref_string])
    assert [op.action for op in plan.ops] == ["uninstall"]
    assert not installer.state(tiny_ref).installed


def test_dry_run_plan_for_a_real_app(installer):
    """Calculator's full plan (runtimes + sizes), without downloading anything."""
    ref = load_flatpakref(FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref")
    seen = {}

    def confirm_plan(plan):
        seen["plan"] = plan
        return False

    with pytest.raises(CancelledError):
        installer.install(ref, Callbacks(confirm_remote=lambda r: True, confirm_plan=confirm_plan))
    plan = seen["plan"]
    assert plan.apps[0].name == "org.gnome.Calculator"
    assert any(op.name == "org.gnome.Platform" for op in plan.runtimes)
    assert plan.download_size > plan.apps[0].download_size


@pytest.mark.parametrize("name", ["adwaita-dark-unsigned.flatpak", "adwaita-dark-signed.flatpak"])
def test_install_bundle(installer, name):
    from porch.core.bundle import load_bundle

    bundle = load_bundle(FIXTURES / "bundle" / name)
    plan = installer.install(bundle, Callbacks(confirm_remote=lambda r: True))
    assert plan.ops[0].action == "install-bundle"
    assert installer.state(bundle, check_updates=False).installed
    installer.remove(bundle.name, Callbacks())


def test_test_app_bundle_listed_and_removed(installer):
    """A real app: install the test app bundle, see it in the list, remove it."""
    from porch.core.bundle import load_bundle
    from porch.core.installed import find_unused_runtimes, list_flatpak_apps

    bundle = load_bundle(FIXTURES / "bundle" / "porch-test-app.flatpak")
    asked = []
    installer.install(bundle, Callbacks(confirm_remote=lambda r: asked.append(r) or True))
    assert asked and asked[0].name == "flathub"  # the bundle's RuntimeRepo
    apps = list_flatpak_apps([installer])
    assert [(a.app_id, a.name, a.version) for a in apps] == [
        ("io.github.darktardigrade.PorchTestApp", "Porch Test App", "1.0.0")
    ]
    assert apps[0].icon_path.endswith(".png")
    installer.remove(bundle.name, Callbacks())
    assert list_flatpak_apps([installer]) == []
    assert isinstance(find_unused_runtimes(installer), list)
