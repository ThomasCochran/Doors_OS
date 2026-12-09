# SPDX-License-Identifier: GPL-3.0-or-later
import pytest
from tests.gui.conftest import pump, wait_for

from porch.core.installed import InstalledApp, UnusedRuntime
from porch.core.installer import InstallPlan, ProgressInfo
from porch.gui import installed_view
from porch.gui.installed_view import InstalledAppsWindow
from porch.gui.uninstall_wizard import UninstallWindow

APPS = [
    InstalledApp("org.gnome.Calculator", "Calculator", version="49.0", installed_size=5_000_000),
    InstalledApp("org.mozilla.firefox", "Firefox", version="144.0", summary="Web Browser"),
    InstalledApp("org.example.Tool", "Tool", kind="appimage"),
]


class FakeInstaller:
    path = None
    scope = scope_key = "user"
    label = "just for you"

    def __init__(self):
        self.removed_refs = []

    def remove_refs(self, refs, callbacks, cancellable):
        self.removed_refs.extend(refs)
        return InstallPlan()


@pytest.fixture(autouse=True)
def no_flathub_check(monkeypatch):
    monkeypatch.setattr(installed_view, "flathub_configured", lambda inst: True)


def make(apps):
    win = InstalledAppsWindow(
        None, installer=FakeInstaller(), lister=lambda: list(apps), installers=[FakeInstaller()]
    )
    win.present()
    assert wait_for(lambda: win.stack.get_visible_child_name() != "loading")
    return win


def test_lists_apps_and_searches():
    win = make(APPS)
    assert win.stack.get_visible_child_name() == "list"
    assert [r.app.name for r in win.rows()] == ["Calculator", "Firefox", "Tool"]
    assert win.count_label.get_label() == "3 apps installed"
    win.search_entry.set_text("browser")
    win.refilter()
    assert [r.app.name for r in win.rows()] == ["Firefox"]
    assert win.count_label.get_label() == "1 of 3 apps"
    win.search_entry.set_text("zzz")
    win.refilter()
    assert win.stack.get_visible_child_name() == "no-results"
    win.close()


def test_empty_state():
    win = make([])
    assert win.stack.get_visible_child_name() == "empty"
    win.close()


def test_listing_error_is_shown():
    def broken():
        raise RuntimeError("boom")

    win = InstalledAppsWindow(None, installer=FakeInstaller(), lister=broken)
    assert wait_for(lambda: win.stack.get_visible_child_name() == "empty")
    assert "couldn't list" in win.empty_page.get_title()
    win.close()


def run_uninstall(delete_data: bool, unused):
    calls = {"removed": [], "data": []}

    def remover(app, callbacks, cancellable):
        callbacks.progress(ProgressInfo(0.5, "Removing"))
        calls["removed"].append(app.app_id)

    def data_remover(app_id):
        calls["data"].append(app_id)
        return 1000

    installer = FakeInstaller()
    win = UninstallWindow(
        None,
        APPS[0],
        installer,
        remover=remover,
        data_remover=data_remover,
        unused_finder=lambda inst: unused,
    )
    win.present()
    pump()
    assert not win.confirm_page.delete_data.get_active()  # off by default
    win.confirm_page.delete_data.set_active(delete_data)
    win.wizard.next()
    assert wait_for(lambda: win.wizard.current is win.done_page)
    return win, calls, installer


def test_uninstall_keeps_data_by_default():
    win, calls, _ = run_uninstall(False, [])
    assert calls == {"removed": ["org.gnome.Calculator"], "data": []}
    assert "was removed" in win.done_page.status_page.get_title()
    assert not win.done_page.cleanup_box.get_visible()
    win.close()


def test_uninstall_with_data_and_cleanup():
    unused = [UnusedRuntime("runtime/org.gnome.Platform/x86_64/47", 900_000_000)]
    win, calls, installer = run_uninstall(True, unused)
    assert calls["data"] == ["org.gnome.Calculator"]
    assert win.done_page.cleanup_box.get_visible()
    assert "900.0 MB" in win.done_page.cleanup_label.get_label()
    win.done_page.cleanup_button.emit("clicked")
    assert wait_for(lambda: installer.removed_refs == [unused[0].ref])
    win.close()


def test_uninstall_failure_is_explained():
    from porch.core.errors import PorchError

    def remover(app, callbacks, cancellable):
        raise PorchError("Porch isn't allowed to do that.", "polkit said no")

    win = UninstallWindow(
        None,
        APPS[0],
        FakeInstaller(),
        remover=remover,
        data_remover=lambda a: 0,
        unused_finder=lambda i: [],
    )
    win.present()
    win.wizard.next()
    assert wait_for(lambda: win.wizard.current is win.done_page)
    assert win.done_page.status_page.get_title() == "Porch isn't allowed to do that."
    win.close()
