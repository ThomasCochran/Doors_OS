# SPDX-License-Identifier: GPL-3.0-or-later
"""Preferences and About."""

from __future__ import annotations

from gi.repository import Adw, Gio, GLib, Gtk

from porch import APP_ID, __version__
from porch.core.config import Settings, load_settings, save_settings

APPEARANCE_CHOICES = [
    ("system", "Follow the system"),
    ("light", "Light"),
    ("dark", "Dark"),
]
SCOPE_CHOICES = [
    ("user", "Just me (no password needed)"),
    ("system", "Everyone on this computer (needs a password)"),
]


def _dialog_base():
    """Adw.PreferencesDialog (libadwaita ≥ 1.5) or the older PreferencesWindow."""
    return getattr(Adw, "PreferencesDialog", None) or Adw.PreferencesWindow


class PreferencesDialog(_dialog_base()):
    __gtype_name__ = "PorchPreferencesDialog"

    def __init__(self, settings: Settings | None = None, on_saved=None):
        super().__init__(title="Preferences")
        self.settings = settings or load_settings()
        self.on_saved = on_saved
        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")

        install = Adw.PreferencesGroup(title="Installing")
        self.scope_row = Adw.ComboRow(
            title="Install apps for",
            subtitle="Flatpak apps can be installed just for you, or for every account.",
            model=Gtk.StringList.new([label for _key, label in SCOPE_CHOICES]),
        )
        keys = [key for key, _label in SCOPE_CHOICES]
        self.scope_row.set_selected(keys.index(self.settings.install_scope))
        self.scope_row.connect("notify::selected", self._changed)
        install.add(self.scope_row)

        self.folder_row = Adw.ActionRow(
            title="AppImage folder", subtitle=str(self.settings.appimage_path)
        )
        self.folder_row.set_use_markup(False)  # a folder name isn't Pango markup
        self.folder_row.set_subtitle_selectable(True)
        choose = Gtk.Button(label="_Choose…", use_underline=True, valign=Gtk.Align.CENTER)
        choose.connect("clicked", self._choose_folder)
        self.folder_row.add_suffix(choose)
        install.add(self.folder_row)
        page.add(install)

        display = Adw.PreferencesGroup(title="Display")
        self.appearance_row = Adw.ComboRow(
            title="Appearance",
            subtitle="Light or dark. Following the system switches along with Dark Mode.",
            model=Gtk.StringList.new([label for _key, label in APPEARANCE_CHOICES]),
        )
        looks = [key for key, _label in APPEARANCE_CHOICES]
        self.appearance_row.set_selected(looks.index(self.settings.appearance))
        self.appearance_row.connect("notify::selected", self._changed)
        display.add(self.appearance_row)
        self.advanced_row = Adw.SwitchRow(
            title="Show advanced details",
            subtitle="Technical names of permissions, runtimes and errors.",
            active=self.settings.show_advanced,
        )
        self.advanced_row.connect("notify::active", self._changed)
        display.add(self.advanced_row)
        page.add(display)
        self.add(page)

    def _changed(self, *_args) -> None:
        self.settings.install_scope = SCOPE_CHOICES[self.scope_row.get_selected()][0]
        self.settings.show_advanced = self.advanced_row.get_active()
        self.settings.appearance = APPEARANCE_CHOICES[self.appearance_row.get_selected()][0]
        self.save()

    def save(self) -> None:
        save_settings(self.settings)
        if self.on_saved:
            self.on_saved(self.settings)

    def set_appimage_folder(self, path: str) -> None:
        self.settings.appimage_folder = path
        self.folder_row.set_subtitle(path)
        self.save()

    def _choose_folder(self, _button) -> None:
        dialog = Gtk.FileDialog(title="Choose the AppImage Folder")
        dialog.set_initial_folder(Gio.File.new_for_path(str(self.settings.appimage_path)))
        root = self.get_root() if isinstance(self, Gtk.Widget) else None
        dialog.select_folder(
            root if isinstance(root, Gtk.Window) else None, None, self._folder_chosen
        )

    def _folder_chosen(self, dialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        if folder is not None and folder.get_path():
            self.set_appimage_folder(folder.get_path())


def about_dialog():
    kwargs = dict(
        application_name="Porch",
        application_icon=APP_ID,
        developer_name="DarkTardigrade",
        version=__version__,
        website="https://github.com/DarkTardigrade/porch",
        issue_url="https://github.com/DarkTardigrade/porch/issues",
        license_type=Gtk.License.GPL_3_0,
        copyright="© 2026 DarkTardigrade and Porch contributors",
        comments="A friendly, step-by-step installer for Linux apps.",
        developers=["DarkTardigrade"],
    )
    cls = getattr(Adw, "AboutDialog", None) or Adw.AboutWindow
    about = cls(**kwargs)
    about.add_credit_section(
        "Built with",
        [
            "GTK https://gtk.org",
            "libadwaita https://gnome.pages.gitlab.gnome.org/libadwaita/",
            "Flatpak https://flatpak.org",
            "PackageKit https://www.freedesktop.org/software/PackageKit/",
        ],
    )
    return about


def present(dialog, parent) -> None:
    """Show an Adw.Dialog (1.5+) or an old-style window, parented correctly."""
    if isinstance(dialog, Gtk.Window):
        if parent is not None:
            dialog.set_transient_for(parent)
        dialog.present()
    else:
        dialog.present(parent)
