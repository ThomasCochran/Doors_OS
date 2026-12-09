# SPDX-License-Identifier: GPL-3.0-or-later
"""The Adw.Application: one window per opened file."""

from __future__ import annotations

import sys

from gi.repository import Adw, Gdk, Gio, Gtk

from porch import APP_ID

# Doors green. Porch's buttons (Next, Install, Update…) and other accents use it instead
# of the system accent color (orange on Ubuntu). libadwaita derives the matching text
# color (--accent-color) from --accent-bg-color, light and dark alike.
ACCENT_GREEN = "#2E9632"
# Above USER priority (800), not the usual APPLICATION (600): anything at USER priority,
# such as ~/.config/gtk-4.0/gtk.css (some themes and tweak tools write one) or a
# distribution's accent setting, otherwise silently wins and Porch stays orange.
ACCENT_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
ACCENT_CSS = f"""
:root {{
  --accent-bg-color: {ACCENT_GREEN};
  --accent-fg-color: #ffffff;
}}
"""
# libadwaita before 1.6 (GTK before 4.16) has named colors instead of CSS variables.
ACCENT_CSS_OLD = f"""
@define-color accent_bg_color {ACCENT_GREEN};
@define-color accent_fg_color #ffffff;
@define-color accent_color {ACCENT_GREEN};
"""


def accent_css() -> str:
    new = (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 6)
    return ACCENT_CSS if new else ACCENT_CSS_OLD


def apply_accent_color(display=None) -> Gtk.CssProvider | None:
    """Make every Porch window use the Doors green accent."""
    display = display or Gdk.Display.get_default()
    if display is None:
        return None
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):  # GTK 4.12+
        provider.load_from_string(accent_css())
    else:
        provider.load_from_data(accent_css(), -1)
    Gtk.StyleContext.add_provider_for_display(display, provider, ACCENT_PRIORITY)
    return provider


# Where desktops keep the light/dark choice. libadwaita already follows the system
# through the desktop portal, but on Cinnamon that depends on which portal answers, so
# Porch also reads these itself. doors-mode sets all of them.
DARK_MODE_KEYS = (
    ("org.x.apps.portal", "color-scheme"),  # Cinnamon's XApp portal: prefer-dark
    ("org.gnome.desktop.interface", "color-scheme"),  # GNOME / GTK portal: prefer-dark
    ("org.cinnamon.desktop.interface", "gtk-theme"),  # e.g. Fluent-Dark
    ("org.gnome.desktop.interface", "gtk-theme"),  # e.g. Adwaita-dark
)


def is_dark_value(value: str) -> bool:
    """``prefer-dark``, ``Fluent-Dark``, ``Adwaita-dark``… (but not ``prefer-light``)."""
    return "dark" in (value or "").lower()


def desktop_settings(keys=DARK_MODE_KEYS) -> list[tuple[Gio.Settings, str]]:
    """The (settings, key) pairs from ``keys`` that exist on this computer."""
    source = Gio.SettingsSchemaSource.get_default()
    found, cache = [], {}
    for schema_id, key in keys:
        schema = source.lookup(schema_id, True) if source else None
        if schema is None or not schema.has_key(key):
            continue
        if schema_id not in cache:
            cache[schema_id] = Gio.Settings.new(schema_id)
        found.append((cache[schema_id], key))
    return found


class DarkModeFollower:
    """Keeps Porch light or dark: as the person chose in Preferences, or like the desktop.

    "system" never forces light: if the desktop's settings don't say dark, libadwaita
    still gets its say (through the portal), so a dark desktop elsewhere still works.
    """

    def __init__(self, appearance: str = "system", sources=None, style_manager=None):
        self.style_manager = style_manager or Adw.StyleManager.get_default()
        self.sources = desktop_settings() if sources is None else sources
        self.appearance = appearance
        for settings, key in self.sources:
            settings.connect(f"changed::{key}", lambda *_args: self.update())
        self.update()

    def desktop_is_dark(self) -> bool:
        return any(is_dark_value(settings.get_string(key)) for settings, key in self.sources)

    def wanted_scheme(self) -> Adw.ColorScheme:
        if self.appearance == "light":
            return Adw.ColorScheme.FORCE_LIGHT
        if self.appearance == "dark" or self.desktop_is_dark():
            return Adw.ColorScheme.FORCE_DARK
        return Adw.ColorScheme.DEFAULT

    def set_appearance(self, appearance: str) -> None:
        self.appearance = appearance
        self.update()

    def update(self) -> None:
        self.style_manager.set_color_scheme(self.wanted_scheme())


class PorchApplication(Adw.Application):
    __gtype_name__ = "PorchApplication"

    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Gtk.Window.set_default_icon_name(APP_ID)
        apply_accent_color()
        from porch.core.config import load_settings

        self.dark_mode = DarkModeFollower(load_settings().appearance)
        add_app_actions(self)

    def do_activate(self) -> None:
        from porch.gui.installed_view import InstalledAppsWindow

        window = self.get_active_window() or InstalledAppsWindow(self)
        window.present()

    def do_open(self, files, _n_files, _hint) -> None:
        from porch.core.errors import PorchError
        from porch.gui.window import InstallWindow

        for file in files:
            path = file.get_path()
            uri = file.get_uri()
            if (
                path is None
                and uri.startswith(("http://", "https://"))
                and uri.endswith(".flatpakref")
            ):
                InstallWindow(self, url=uri).present()
                continue
            window = InstallWindow(self, path)
            if path is None:  # e.g. an http:// link dragged in
                window.show_error(
                    PorchError(
                        "Porch can only open files that are on this computer.",
                        f"Not a local file: {file.get_uri()}",
                    ),
                    can_retry=False,
                )
            window.present()


ACCELS = {
    "app.preferences": ["<Control>comma"],
    "app.quit": ["<Control>q"],
    "app.shortcuts": ["<Control>question"],
    "win.close": ["<Control>w"],
    "win.open": ["<Control>o"],
    "win.search": ["<Control>f"],
}


def add_app_actions(app: Gtk.Application) -> None:
    from porch.gui.preferences import PreferencesDialog, about_dialog, present

    def action(name, callback):
        act = Gio.SimpleAction.new(name, None)
        act.connect("activate", lambda *_args: callback())
        app.add_action(act)

    def saved(settings) -> None:
        follower = getattr(app, "dark_mode", None)
        if follower is not None:
            follower.set_appearance(settings.appearance)

    action(
        "preferences",
        lambda: present(PreferencesDialog(on_saved=saved), app.get_active_window()),
    )
    action("about", lambda: present(about_dialog(), app.get_active_window()))
    action("shortcuts", lambda: present(shortcuts_window(), app.get_active_window()))
    action("quit", app.quit)
    for name, accels in ACCELS.items():
        app.set_accels_for_action(name, accels)


SHORTCUTS = [
    (
        "General",
        [
            ("<Control>o", "Open an app file"),
            ("<Control>f", "Search apps"),
            ("<Control>comma", "Preferences"),
            ("<Control>w", "Close window"),
            ("<Control>q", "Quit"),
        ],
    ),
    (
        "Install wizard",
        [("Return", "Next step"), ("Escape", "Cancel"), ("<Alt>b", "Back")],
    ),
]


def shortcuts_window() -> Gtk.Window:
    window = Gtk.ShortcutsWindow(modal=True)
    section = Gtk.ShortcutsSection(section_name="main", visible=True)
    for title, items in SHORTCUTS:
        group = Gtk.ShortcutsGroup(title=title)
        for accel, text in items:
            group.append(Gtk.ShortcutsShortcut(accelerator=accel, title=text)) if hasattr(
                group, "append"
            ) else group.add_shortcut(Gtk.ShortcutsShortcut(accelerator=accel, title=text))
        section.append(group) if hasattr(section, "append") else section.add_group(group)
    window.set_child(section) if not hasattr(window, "add_section") else window.add_section(section)
    return window


def add_window_actions(window: Gtk.ApplicationWindow, open_file=None, search=None) -> None:
    """win.close / win.open / win.search, matching the accelerators in ACCELS."""

    def action(name, callback):
        act = Gio.SimpleAction.new(name, None)
        act.connect("activate", lambda *_args: callback())
        window.add_action(act)

    action("close", window.close)
    if open_file is not None:
        action("open", open_file)
    if search is not None:
        action("search", search)


def main_menu() -> Gio.Menu:
    menu = Gio.Menu()
    menu.append("_Preferences", "app.preferences")
    menu.append("_Keyboard Shortcuts", "app.shortcuts")
    menu.append("_About Porch", "app.about")
    return menu


def menu_button() -> Gtk.MenuButton:
    button = Gtk.MenuButton(
        icon_name="open-menu-symbolic",
        menu_model=main_menu(),
        primary=True,
        tooltip_text="Main Menu",
    )
    button.update_property([Gtk.AccessibleProperty.LABEL], ["Main Menu"])
    return button


def install_crash_guard() -> None:
    """Log unexpected errors and show them, instead of silently dying."""
    from porch.core.log import get_logger

    log = get_logger("crash")
    previous = sys.excepthook

    def hook(exc_type, exc, tb):
        log.error("unexpected error", exc_info=(exc_type, exc, tb))
        app = Gio.Application.get_default()
        window = app.get_active_window() if app else None
        if window is not None:
            from porch.gui.dialogs import confirm

            confirm(
                window,
                "Something unexpected went wrong",
                f"Porch hit a problem it didn't expect ({exc_type.__name__}: {exc}). "
                "It's been written to Porch's log file.",
                "_OK",
                lambda _a: None,
                no_label="_Close",
            )
        previous(exc_type, exc, tb)

    sys.excepthook = hook


def run(argv: list[str] | None = None) -> int:
    install_crash_guard()
    app = PorchApplication()
    return app.run([sys.argv[0], *(argv or [])])
