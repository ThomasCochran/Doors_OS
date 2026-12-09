# SPDX-License-Identifier: GPL-3.0-or-later
"""v0.12.0: accessibility, keyboard, preferences, about."""

from pathlib import Path

import pytest
from gi.repository import Gtk
from tests.gui.conftest import pump, wait_for

from conftest import FIXTURES, FakeFlathub, FakePeek
from porch.core.appstream import FlathubClient
from porch.core.config import load_settings
from porch.core.flatpakref import load_flatpakref
from porch.core.inspect import inspect_ref
from porch.core.installed import InstalledApp
from porch.core.installer import FlatpakInstaller, InstallPlan
from porch.gui import installed_view
from porch.gui.installed_view import InstalledAppsWindow
from porch.gui.preferences import PreferencesDialog, about_dialog
from porch.gui.uninstall_wizard import UninstallWindow
from porch.gui.window import InstallWindow

ROOT = Path(__file__).resolve().parents[2]


def report(app_id="org.mozilla.firefox"):
    ref = load_flatpakref(FIXTURES / "flatpakref" / f"{app_id}.flatpakref")
    return inspect_ref(ref, flathub=FlathubClient(fetch=FakeFlathub()), peek=FakePeek())


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def _toolkit_owned(button) -> bool:
    """GTK/libadwaita's own buttons (window controls, back button, menu toggles) carry
    built-in accessible names, so only Porch's buttons are checked."""
    parent = button.get_parent()
    owners = (
        "WindowControls",
        "AdwBackButton",
        "MenuButton",
        "Expander",
        "AdwExpanderRow",
        "AdwViewSwitcher",  # tab buttons are named after their page
    )
    while parent is not None:
        if type(parent).__name__ in owners or parent.__gtype__.name in owners:
            return True
        parent = parent.get_parent()
    return False


def buttons_without_names(root):
    """Porch buttons a screen reader couldn't announce: no label and no tooltip."""
    bad = []
    for w in walk(root):
        if isinstance(w, Gtk.Button | Gtk.MenuButton) and w.get_visible() and not _toolkit_owned(w):
            name = (w.get_label() if hasattr(w, "get_label") else None) or w.get_tooltip_text()
            if not name:
                bad.append(w)
    return bad


def labelled_buttons_without_mnemonic(root):
    bad = []
    for w in walk(root):
        if (
            type(w) is Gtk.Button
            and w.get_label()
            and w.get_visible()
            and not (w.get_use_underline() and "_" in w.get_label())
        ):
            bad.append(w.get_label())
    return bad


class FakeInstaller:
    path = None
    scope = scope_key = "user"
    label = "just for you"

    def state(self, ref, check_updates=True):
        from porch.core.installer import InstallState

        return InstallState(False)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(installed_view, "flathub_configured", lambda inst: True)
    monkeypatch.setattr("porch.gui.window.http_get", lambda url: b"")


def test_install_window_accessibility():
    win = InstallWindow(
        None, report=report(), installer=FakeInstaller(), estimator=lambda r, i: InstallPlan([])
    )
    win.present()
    for page in win.wizard.pages[:3]:  # the pages before Install
        win.wizard.go_to_page(page)
        pump(0.05)
        assert buttons_without_names(win) == []
    assert labelled_buttons_without_mnemonic(win) == []
    win.close()


def test_installed_view_accessibility():
    apps = [InstalledApp("org.example.A", "A"), InstalledApp("org.example.B", "B")]
    win = InstalledAppsWindow(
        None, installer=FakeInstaller(), lister=lambda: apps, installers=[FakeInstaller()]
    )
    win.present()
    assert wait_for(lambda: len(win.rows()) == 2)
    assert buttons_without_names(win) == []
    assert labelled_buttons_without_mnemonic(win) == []
    uninstall = UninstallWindow(
        None, apps[0], FakeInstaller(), data_remover=lambda a: 0, unused_finder=lambda i: []
    )
    assert buttons_without_names(uninstall) == []
    win.close()
    uninstall.close()


def test_keyboard_shortcuts_are_registered():
    from porch.gui.application import ACCELS, PorchApplication

    app = PorchApplication()
    app.register(None)
    app.do_startup() if not app.get_is_registered() else None
    for action, accels in ACCELS.items():
        if action.startswith("app."):
            assert app.get_accels_for_action(action) == accels


def test_ctrl_f_toggles_search():
    win = InstalledAppsWindow(None, installer=FakeInstaller(), lister=lambda: [])
    win.present()
    assert not win.search_button.get_active()
    win.activate_action("win.search", None)
    assert win.search_button.get_active()
    win.close()


def test_preferences_save_and_apply(isolated_xdg):
    saved = []
    prefs = PreferencesDialog(on_saved=saved.append)
    prefs.scope_row.set_selected(1)
    prefs.advanced_row.set_active(True)
    prefs.set_appimage_folder(str(isolated_xdg / "Apps"))
    settings = load_settings()
    assert settings.install_scope == "system"
    assert settings.show_advanced
    assert settings.appimage_path == isolated_xdg / "Apps"
    assert FlatpakInstaller().scope == "system"  # new installers follow the setting
    from porch.core.appimage import default_folder

    assert default_folder() == isolated_xdg / "Apps"
    win = InstallWindow(
        None, report=report(), installer=FakeInstaller(), estimator=lambda r, i: InstallPlan([])
    )
    assert win.permissions.show_keys  # advanced: raw permission names shown
    win.close()


def test_about_dialog():
    about = about_dialog()
    assert about.get_application_name() == "Porch"
    assert about.get_license_type() == Gtk.License.GPL_3_0


def _rendered_color(widget):
    """The (r, g, b) a widget is drawn with, a little in from its left edge."""
    from gi.repository import Gdk, Graphene

    window = widget.get_root()
    w, h = widget.get_width(), widget.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, w, h)
    texture = window.get_renderer().render_texture(
        snapshot.to_node(), Graphene.Rect().init(0, 0, w, h)
    )
    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
    data, stride = downloader.download_bytes()
    raw = data.get_data()
    offset = (h // 2) * stride + (w // 6) * 4
    return tuple(raw[offset : offset + 3])


def test_accent_color_is_doors_green():
    """Porch's buttons are drawn in the Doors green (#2E9632), not the system accent
    (orange on Ubuntu). Checks the drawn pixels: a stylesheet that loads fine can still
    lose to libadwaita's own accent, which is what happened at first."""
    from gi.repository import Gdk

    from porch.gui.application import ACCENT_GREEN, accent_css, apply_accent_color

    assert ACCENT_GREEN.lower() == "#2e9632"
    assert ACCENT_GREEN in accent_css()
    # Like Ubuntu's orange accent or a ~/.config/gtk-4.0/gtk.css: Porch must still win.
    display = Gdk.Display.get_default()
    system = Gtk.CssProvider()
    system.load_from_string(":root { --accent-bg-color: #ed5b00; }")
    Gtk.StyleContext.add_provider_for_display(display, system, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    provider = apply_accent_color()
    assert provider is not None
    window = Gtk.Window()
    button = Gtk.Button(label="Next", css_classes=["suggested-action"])
    window.set_child(button)
    window.present()
    assert wait_for(lambda: button.get_width() > 0)
    pump(0.2)
    try:
        assert _rendered_color(button) == (0x2E, 0x96, 0x32)
    finally:
        window.destroy()
        Gtk.StyleContext.remove_provider_for_display(display, provider)
        Gtk.StyleContext.remove_provider_for_display(display, system)


class FakeDesktopSettings:
    """Stands in for a Gio.Settings: get_string() and changed::KEY signals."""

    def __init__(self, **values):
        self.values = values
        self.handlers = []

    def get_string(self, key):
        return self.values.get(key.replace("-", "_"), "")

    def connect(self, signal, callback):
        self.handlers.append((signal, callback))

    def set(self, key, value):
        self.values[key.replace("-", "_")] = value
        for signal, callback in self.handlers:
            if signal == f"changed::{key}":
                callback(self, key)


class FakeStyleManager:
    def __init__(self):
        self.scheme = None

    def set_color_scheme(self, scheme):
        self.scheme = scheme


def test_dark_mode_follows_the_desktop_live():
    """Doors' Dark Mode / Light Mode (doors-mode) switches Porch while it's open."""
    from gi.repository import Adw

    from porch.gui.application import DarkModeFollower, is_dark_value

    assert is_dark_value("prefer-dark") and is_dark_value("Fluent-Dark")
    assert not is_dark_value("prefer-light") and not is_dark_value("Fluent-Light")
    cinnamon = FakeDesktopSettings(gtk_theme="Fluent-Light")
    portal = FakeDesktopSettings(color_scheme="prefer-light")
    style = FakeStyleManager()
    follower = DarkModeFollower(
        "system", sources=[(cinnamon, "gtk-theme"), (portal, "color-scheme")], style_manager=style
    )
    # Light desktop: don't force light, let libadwaita (the portal) have its say too.
    assert style.scheme == Adw.ColorScheme.DEFAULT
    cinnamon.set("gtk-theme", "Fluent-Dark")
    assert style.scheme == Adw.ColorScheme.FORCE_DARK
    cinnamon.set("gtk-theme", "Fluent-Light")
    portal.set("color-scheme", "prefer-dark")  # either sign of dark is enough
    assert style.scheme == Adw.ColorScheme.FORCE_DARK
    # The person's own choice in Preferences wins over the desktop.
    follower.set_appearance("light")
    assert style.scheme == Adw.ColorScheme.FORCE_LIGHT
    follower.set_appearance("dark")
    portal.set("color-scheme", "prefer-light")
    assert style.scheme == Adw.ColorScheme.FORCE_DARK
    follower.set_appearance("system")
    assert style.scheme == Adw.ColorScheme.DEFAULT


def test_dark_mode_without_any_desktop_settings():
    """Other desktops (no Cinnamon/GNOME keys): libadwaita alone decides."""
    from gi.repository import Adw

    from porch.gui.application import DarkModeFollower

    style = FakeStyleManager()
    DarkModeFollower("system", sources=[], style_manager=style)
    assert style.scheme == Adw.ColorScheme.DEFAULT


def test_appearance_preference_is_saved(isolated_xdg):
    saved = []
    prefs = PreferencesDialog(on_saved=saved.append)
    assert prefs.appearance_row.get_selected() == 0  # Follow the system
    prefs.appearance_row.set_selected(2)
    assert load_settings().appearance == "dark"
    assert saved[-1].appearance == "dark"
