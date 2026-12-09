# SPDX-License-Identifier: GPL-3.0-or-later
"""The "Find Apps" tab."""

import pytest
from tests.gui.conftest import pump, wait_for

from porch.core.installed import InstalledApp
from porch.core.preflight import OfflineError
from porch.core.store import StoreApp
from porch.gui import installed_view
from porch.gui.installed_view import InstalledAppsWindow
from porch.gui.store_view import StoreView

GIMP = StoreApp("org.gimp.GIMP", "GIMP", "Image editor", "The GIMP team", "https://x/i.png", True)
KRITA = StoreApp("org.kde.krita", "Krita", "Digital painting", "KDE")


def found(query):
    return [] if query == "zzz" else [GIMP, KRITA]


def make_view(search=found, installed=frozenset()):
    chosen = []
    view = StoreView(
        chosen.append,
        installed_ids=lambda: set(installed),
        search=search,
        fetch_icon=lambda url: b"not an image",
    )
    return view, chosen


def test_starts_with_a_hint():
    view, _ = make_view()
    assert view.stack.get_visible_child_name() == "start"


def test_search_shows_results_and_installs():
    view, chosen = make_view(installed={"org.kde.krita"})
    view.entry.set_text("paint")
    view.run_search()
    assert wait_for(lambda: view.stack.get_visible_child_name() == "list")
    rows = view.rows()
    assert [r.app.name for r in rows] == ["GIMP", "Krita"]
    assert "by The GIMP team" in rows[0].get_subtitle()
    assert rows[1].install_button is None  # already installed
    rows[0].install_button.emit("clicked")
    assert chosen == [GIMP]
    pump(0.1)  # the broken icon is ignored, not a crash


def test_nothing_found():
    view, _ = make_view()
    view.entry.set_text("zzz")
    view.run_search()
    assert wait_for(lambda: view.stack.get_visible_child_name() == "no-results")
    assert "zzz" in view.no_results.get_description()


def test_clearing_the_search_goes_back_to_the_hint():
    view, _ = make_view()
    view.entry.set_text("paint")
    view.run_search()
    assert wait_for(lambda: view.stack.get_visible_child_name() == "list")
    view.entry.set_text("")
    view.run_search()
    assert view.stack.get_visible_child_name() == "start"
    assert view.rows() == []


def test_offline_then_try_again():
    state = {"online": False}

    def search(query):
        if not state["online"]:
            raise OfflineError("You're not connected to the internet.")
        return [GIMP]

    view, _ = make_view(search=search)
    view.entry.set_text("gimp")
    view.run_search()
    assert wait_for(lambda: view.stack.get_visible_child_name() == "problem")
    assert view.problem_page.get_title() == "You're not connected to the internet"
    state["online"] = True
    view.problem_page.get_child().emit("clicked")
    assert wait_for(lambda: view.stack.get_visible_child_name() == "list")


def test_an_older_search_never_replaces_a_newer_one():
    view, _ = make_view()
    view._generation = 5
    view._show_results(4, "old", [KRITA])
    view._show_problem(4, OfflineError("x"))
    assert view.rows() == []
    assert view.stack.get_visible_child_name() == "start"


# --- the tab in the main window ------------------------------------------------------


class FakeInstaller:
    path = None
    scope = scope_key = "user"
    label = "just for you"


@pytest.fixture(autouse=True)
def no_flathub_check(monkeypatch):
    monkeypatch.setattr(installed_view, "flathub_configured", lambda inst: True)


def make_window():
    apps = [InstalledApp("org.gimp.GIMP", "GIMP")]
    win = InstalledAppsWindow(
        None, installer=FakeInstaller(), lister=lambda: apps, installers=[FakeInstaller()]
    )
    win.store.search = found
    win.store.fetch_icon = lambda url: b""
    win.present()
    assert wait_for(lambda: win.stack.get_visible_child_name() == "list")
    return win


def test_find_apps_tab():
    win = make_window()
    assert win.view_stack.get_visible_child_name() == "installed"
    assert win.search_button.get_visible()
    win.show_tab("find")
    pump()
    assert not win.search_button.get_visible()
    assert win.search_bar.get_key_capture_widget() is None
    win.activate_action("win.search", None)  # Ctrl+F goes to the Flathub search box
    assert not win.search_button.get_active()
    win.store.entry.set_text("paint")
    win.store.run_search()
    assert wait_for(lambda: len(win.store.rows()) == 2)
    gimp, krita = win.store.rows()
    assert gimp.install_button is None  # it's in the Installed list
    assert krita.install_button is not None
    win.show_tab("installed")
    pump()
    assert win.search_button.get_visible()
    assert win.search_bar.get_key_capture_widget() is win
    win.close()


def test_install_from_store_opens_the_wizard(monkeypatch):
    from porch.gui import window as window_module

    opened = []

    class FakeInstallWindow:
        def __init__(self, application, url=None, installer=None):
            opened.append((url, installer))

        def set_transient_for(self, parent):
            pass

        def connect(self, *args):
            pass

        def present(self):
            pass

    monkeypatch.setattr(window_module, "InstallWindow", FakeInstallWindow)
    win = make_window()
    win.install_from_store(KRITA)
    assert opened == [
        ("https://dl.flathub.org/repo/appstream/org.kde.krita.flatpakref", win.installer)
    ]
    win.close()
