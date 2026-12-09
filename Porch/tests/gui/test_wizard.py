# SPDX-License-Identifier: GPL-3.0-or-later
import time

import pytest
from gi.repository import Adw, Gtk
from tests.gui.conftest import pump, wait_for

from conftest import APP_IDS, FIXTURES, FakeFlathub, FakePeek
from porch.core.appstream import FlathubClient
from porch.core.errors import CancelledError, explain_error
from porch.core.flatpakref import load_flatpakref
from porch.core.inspect import inspect_ref
from porch.core.installer import (
    InstallPlan,
    InstallState,
    PlannedOp,
    ProgressInfo,
    RemoteRequest,
)
from porch.gui import window as window_mod
from porch.gui.installed_view import InstalledAppsWindow
from porch.gui.pages import WelcomePage
from porch.gui.window import InstallWindow
from porch.gui.wizard import Wizard, WizardPage


def report_for(app_id="org.gnome.Calculator"):
    ref = load_flatpakref(FIXTURES / "flatpakref" / f"{app_id}.flatpakref")
    return inspect_ref(ref, flathub=FlathubClient(fetch=FakeFlathub()), peek=FakePeek())


PLAN = InstallPlan(
    [
        PlannedOp(
            "install", "runtime/org.gnome.Platform/x86_64/49", "flathub", 400_000_000, 1_000_000_000
        ),
        PlannedOp(
            "install", "app/org.gnome.Calculator/x86_64/stable", "flathub", 2_000_000, 5_000_000
        ),
    ]
)


class FakeInstaller:
    path = None
    scope = scope_key = "user"

    def __init__(self, fail=None, slow=0.0, ask_remote=False, state=None):
        self.fail, self.slow, self.ask_remote = fail, slow, ask_remote
        self.installed = []
        self.updated = []
        self.remote_answer = None
        self._state = state or InstallState(installed=False)

    def state(self, ref, check_updates=True):
        return self._state

    def update(self, ref, callbacks, cancellable=None):
        callbacks.progress(ProgressInfo(0.5, "Updating"))
        self.updated.append(ref.name)
        return PLAN

    def install(self, source, callbacks, cancellable=None, reinstall=False):
        if self.ask_remote:
            self.remote_answer = callbacks.confirm_remote(
                RemoteRequest("flathub", "https://dl.flathub.org/repo/", False)
            )
        for i in range(5):
            if cancellable is not None and cancellable.is_cancelled():
                raise CancelledError("The installation was cancelled.")
            callbacks.progress(ProgressInfo(i / 5, f"Installing ({i + 1} of 5)"))
            time.sleep(self.slow)
        if self.fail:
            raise self.fail
        self.installed.append(source.name)
        return PLAN


def make_window(app_id="org.gnome.Calculator", size=None, **kwargs):
    installer = kwargs.pop("installer", FakeInstaller())
    win = InstallWindow(
        None,
        report=report_for(app_id),
        installer=installer,
        estimator=lambda ref, inst: PLAN,
        **kwargs,
    )
    if size:
        win.set_default_size(*size)
    win.present()
    pump()
    return win, installer


@pytest.fixture(autouse=True)
def no_network_icons(monkeypatch):
    monkeypatch.setattr(window_mod, "http_get", lambda url: b"")


@pytest.fixture
def auto_confirm(monkeypatch):
    answers = {"value": True, "asked": []}

    def fake_confirm(parent, heading, body, yes, on_answer, **kw):
        answers["asked"].append(heading)
        on_answer(answers["value"])

    monkeypatch.setattr(window_mod, "confirm", fake_confirm)
    return answers


def test_wizard_navigation():
    pages = [WizardPage(), WizardPage(), WizardPage()]
    wizard = Wizard(pages)
    window = Gtk.Window()
    window.set_child(wizard)
    window.present()
    pump()
    assert wizard.index == 0
    assert not wizard.back_button.get_visible()
    wizard.next_button.emit("clicked")
    assert wizard.index == 1
    pages[1].set_property("ready", False)
    assert not wizard.actions.lookup_action("next").get_enabled()
    wizard.next()
    assert wizard.index == 1
    pages[1].set_property("ready", True)
    wizard.back_button.emit("clicked")
    assert wizard.index == 0
    events = []
    wizard.connect("cancel-requested", lambda *_: events.append("cancel"))
    wizard.connect("finished", lambda *_: events.append("finished"))
    wizard.activate_action("wizard.cancel", None)
    wizard.go_to(2)
    wizard.activate_action("wizard.next", None)
    assert events == ["cancel", "finished"]
    window.destroy()


@pytest.mark.parametrize("app_id", APP_IDS[:5])
def test_full_flow_for_five_apps(app_id):
    win, installer = make_window(app_id)
    wiz = win.wizard
    report = win.report
    assert win.welcome.name_label.get_label() == report.display_name
    assert win.root_stack.get_visible_child_name() == "wizard"
    wiz.next()
    wiz.next()
    assert wiz.current is win.summary
    assert win.summary.download_row.get_subtitle() == "402.0 MB"
    assert "org.gnome.Platform" in win.summary.runtime_row.get_subtitle()
    wiz.next()
    assert wiz.current is win.installing
    assert wait_for(lambda: wiz.current is win.finished)
    assert installer.installed == [app_id]
    assert f"{report.display_name} is ready" == win.finished.status_page.get_title()
    win.close()


def test_progress_is_shown_live():
    win, _ = make_window(installer=FakeInstaller(slow=0.05))
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: "of 5" in win.installing.status.get_label())
    assert wait_for(lambda: win.wizard.current is win.finished)
    win.close()


def test_install_error_shows_plain_message_and_details():
    err = explain_error("flatpak-error-quark", 18, "No space left on device")
    win, _ = make_window(installer=FakeInstaller(fail=err))
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "error")
    assert "disk space" in win.error_view.message.get_label()
    assert "No space left" in win.error_view.details.get_label()
    assert win.error_view.retry_button.get_visible()
    win.retry()
    assert win.wizard.current is win.summary
    win.close()


def test_cancel_mid_install(auto_confirm):
    win, installer = make_window(installer=FakeInstaller(slow=0.2))
    closed = []
    win.connect("close-request", lambda *_: closed.append(True) and False)
    win.wizard.go_to_page(win.installing)
    pump(0.1)
    assert win.busy
    win.wizard.activate_action("wizard.cancel", None)
    assert auto_confirm["asked"] == ["Stop installing?"]
    assert wait_for(lambda: not win.busy)
    assert installer.installed == []


def test_cancel_before_installing_just_closes(auto_confirm):
    win, _ = make_window()
    win.wizard.activate_action("wizard.cancel", None)
    assert auto_confirm["asked"] == []


def test_remote_question_is_asked(auto_confirm):
    win, installer = make_window(installer=FakeInstaller(ask_remote=True))
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert auto_confirm["asked"] == ["Add the source “flathub”?"]
    assert installer.remote_answer is True
    win.close()


def test_launch_now_calls_core():
    launched = []
    win, _ = make_window(launcher=launched.append)
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: win.wizard.current is win.finished)
    win.finished.launch_button.emit("clicked")
    assert wait_for(lambda: launched == ["org.gnome.Calculator"])


def test_loading_from_file_uses_inspector():
    path = str(FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref")
    win = InstallWindow(
        None,
        path=path,
        installer=FakeInstaller(),
        inspector=lambda p: report_for(),
        estimator=lambda r, i: PLAN,
    )
    win.present()
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "wizard")
    assert win.welcome.name_label.get_label() == "Calculator"
    win.close()


def test_bad_file_shows_error(tmp_path):
    bad = tmp_path / "bad.flatpakref"
    bad.write_text("nope")
    win = InstallWindow(None, path=str(bad), installer=FakeInstaller(), estimator=lambda r, i: PLAN)
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "error")
    assert "isn't a Flatpak app link" in win.error_view.message.get_label()
    assert not win.error_view.retry_button.get_visible()
    win.close()


def test_permissions_page_groups():
    win, _ = make_window("org.mozilla.firefox")
    titles = []
    child = win.permissions.box.get_first_child()
    while child:
        if isinstance(child, Adw.PreferencesGroup):
            titles.append(child.get_title())
        child = child.get_next_sibling()
    assert "Files" in titles and "Hardware" in titles
    win.close()


def test_small_window_and_dark_mode():
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    win, _ = make_window(size=(360, 400))
    pump(0.2)
    assert win.get_width() <= 400
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)
    win.close()


def test_start_window(monkeypatch):
    from porch.gui import installed_view

    monkeypatch.setattr(installed_view, "list_installed", lambda installers: [])
    window = InstalledAppsWindow(None, installer=FakeInstaller())
    window.present()
    pump()
    window.close()


def test_unsigned_bundle_shows_warning_page():
    from porch.core.inspect import inspect_file

    report = inspect_file(FIXTURES / "bundle" / "adwaita-dark-unsigned.flatpak")
    win = InstallWindow(
        None, report=report, installer=FakeInstaller(), estimator=lambda r, i: InstallPlan([])
    )
    win.present()
    pump()
    wiz = win.wizard
    assert len(wiz.pages) == 6
    wiz.next()
    assert wiz.current is win.unsigned_warning
    wiz.next()
    assert wiz.current is win.unsigned_warning  # blocked until acknowledged
    win.unsigned_warning.check.set_active(True)
    wiz.next()
    assert wiz.current is win.permissions
    win.close()


def test_signed_bundle_has_no_warning_page():
    from porch.core.inspect import inspect_file

    report = inspect_file(FIXTURES / "bundle" / "adwaita-dark-signed.flatpak")
    win = InstallWindow(
        None, report=report, installer=FakeInstaller(), estimator=lambda r, i: InstallPlan([])
    )
    assert len(win.wizard.pages) == 5
    win.close()


def test_welcome_truncates_long_descriptions():
    page = WelcomePage()
    report = report_for("org.libreoffice.LibreOffice")
    report.details.description = "word " * 400
    page.set_report(report)
    assert len(page.description_label.get_label()) <= 702


# --- v0.7.0 hardening -----------------------------------------------------------


def test_offline_shows_retry_and_recovers():
    path = str(FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref")
    online = {"value": False}
    win = InstallWindow(
        None,
        path=path,
        installer=FakeInstaller(),
        inspector=lambda p: report_for(),
        estimator=lambda r, i: PLAN,
        online_check=lambda url: online["value"],
    )
    win.present()
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "error")
    assert win.error_view.message.get_label() == "You're not connected to the internet."
    assert win.error_view.retry_button.get_visible()
    online["value"] = True
    win.error_view.retry_button.emit("clicked")
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "wizard")
    win.close()


def test_already_installed_offers_open():
    state = InstallState(True, version="49.0", update_available=False)
    win, _ = make_window(installer=FakeInstaller(state=state))
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "installed")
    view = win.installed_view
    assert "already installed" in view.status_page.get_title()
    assert view.open_button.get_visible()
    assert not view.update_button.get_visible()
    win.close()


def test_update_available_offers_update():
    state = InstallState(True, version="48.0", update_available=True)
    installer = FakeInstaller(state=state)
    win, _ = make_window(installer=installer)
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "installed")
    assert win.installed_view.update_button.get_visible()
    win.installed_view.update_button.emit("clicked")
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert installer.updated == ["org.gnome.Calculator"]
    assert installer.installed == []
    assert "up to date" in win.finished.status_page.get_title()
    win.close()


def test_older_bundle_is_explained_not_installed():
    from porch.core.inspect import inspect_file

    report = inspect_file(FIXTURES / "bundle" / "adwaita-dark-signed.flatpak")
    report.details.version = "1.0"
    installer = FakeInstaller(state=InstallState(True, version="2.0"))
    win = InstallWindow(
        None, report=report, installer=installer, estimator=lambda r, i: InstallPlan([])
    )
    win.present()
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "installed")
    assert "newer" in win.installed_view.status_page.get_title()
    assert not win.installed_view.update_button.get_visible()
    win.close()


def test_disk_full_error_page():
    from porch.core.preflight import NotEnoughSpaceError

    err = NotEnoughSpaceError(
        "There isn't enough free disk space to install this app.",
        "Needs about 1.2 GB, but only 300.0 MB is free",
    )
    win, _ = make_window(installer=FakeInstaller(fail=err))
    win.wizard.go_to_page(win.installing)
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "error")
    assert "disk space" in win.error_view.message.get_label()
    assert "300.0 MB" in win.error_view.details.get_label()
    win.close()


def test_eol_warning_on_welcome_page():
    from porch.core.flatpak_backend import RemoteRefInfo

    report = report_for()
    report.runtime_info = RemoteRefInfo(eol="old")
    win = InstallWindow(None, report=report, installer=FakeInstaller(), estimator=lambda r, i: PLAN)
    assert win.welcome.warnings_box.get_visible()
    win.close()


def test_start_window_flathub_banner(monkeypatch):
    from porch.gui import installed_view

    monkeypatch.setattr(installed_view, "flathub_configured", lambda inst: False)
    monkeypatch.setattr(installed_view, "list_installed", lambda installers: [])
    window = InstalledAppsWindow(None, installer=FakeInstaller())
    window.present()
    assert wait_for(lambda: window.flathub_banner.get_revealed())
    window.close()
