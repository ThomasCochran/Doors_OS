# SPDX-License-Identifier: GPL-3.0-or-later
""" "This is a Windows program. Here are your options." """

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, GObject, Gtk

from porch.core.windows import HONESTY, LUTRIS_HONESTY, FlathubApp, Suggestion
from porch.gui.widgets import label, scrolled


class WindowsHelpView(Gtk.Box):
    __gtype_name__ = "PorchWindowsHelpView"

    def __init__(
        self,
        on_install: Callable[[FlathubApp], None],
        on_setup: Callable[[], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.on_install = on_install
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        icon = Gtk.Image(icon_name="application-x-executable", pixel_size=96)
        self.heading = label("This is a Windows program", "title-1", xalign=0.5)
        self.intro = label("", xalign=0.5)
        box.append(icon)
        box.append(self.heading)
        box.append(self.intro)

        self.native_group = Adw.PreferencesGroup(title="Recommended")
        self.alt_group = Adw.PreferencesGroup(title="Linux apps that do the same job")
        box.append(self.native_group)
        box.append(self.alt_group)

        # Porch does the setting up itself (Bottles or Lutris): no other app to learn.
        setup = Adw.PreferencesGroup(title="Use the Windows program anyway")
        self.setup_row = Adw.ActionRow(
            title="Set it up with Bottles", subtitle=HONESTY, subtitle_lines=0
        )
        self.setup_row.add_prefix(Gtk.Image(icon_name="applications-games-symbolic"))
        self.setup_button = Gtk.Button(label="_Set Up", use_underline=True, valign=Gtk.Align.CENTER)
        self.setup_button.connect("clicked", lambda *_args: on_setup())
        self.setup_row.add_suffix(self.setup_button)
        setup.add(self.setup_row)
        box.append(setup)
        self.append(scrolled(box))
        self._rows: list[Adw.ActionRow] = []

    def _app_row(self, app: FlathubApp, suggested: bool) -> Adw.ActionRow:
        row = Adw.ActionRow(
            title=GObject.markup_escape_text(app.name),
            subtitle=GObject.markup_escape_text(app.why or "On Flathub"),
            subtitle_lines=0,
        )
        button = Gtk.Button(label="_Install", use_underline=True, valign=Gtk.Align.CENTER)
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Install {app.name}"])
        if suggested:
            button.add_css_class("suggested-action")
        button.connect("clicked", lambda *_args: self.on_install(app))
        row.add_suffix(button)
        row.install_button = button
        self._rows.append(row)
        return row

    def show(self, suggestion: Suggestion, helper_installed: bool | None = None) -> None:
        """``helper_installed``: is Bottles (or Lutris) there already? ``None``: not known yet."""
        program = suggestion.program
        for row in self._rows:  # show() can be called again (e.g. once Bottles is checked)
            for group in (self.native_group, self.alt_group):
                if row.get_ancestor(Adw.PreferencesGroup) is group:
                    group.remove(row)
        self._rows.clear()
        for group in (self.native_group, self.alt_group):
            group.set_visible(False)
        name = suggestion.windows_name or program.name
        if suggestion.native:
            self.intro.set_label(
                "Linux can't install Windows programs directly, but "
                f"{suggestion.native.name} has a version made for Linux."
            )
            self.native_group.add(self._app_row(suggestion.native, True))
            self.native_group.set_visible(True)
        elif suggestion.alternatives:
            self.intro.set_label(
                "Linux can't install Windows programs directly. There's no Linux version "
                f"of {name}, but these apps do the same job."
            )
        else:
            self.intro.set_label(
                "Linux can't install Windows programs directly, and Porch doesn't know a "
                f"Linux version of “{name}”. Porch can set it up to run anyway."
            )
        for alt in suggestion.alternatives:
            self.alt_group.add(self._app_row(alt, not suggestion.native))
        self.alt_group.set_visible(bool(suggestion.alternatives))
        if suggestion.native and suggestion.alternatives:
            self.alt_group.set_title("Other good choices")
        helper = "Lutris" if suggestion.lutris else "Bottles"
        if suggestion.lutris:
            self.setup_row.set_title(f"Set up {suggestion.lutris.name} with Lutris")
            subtitle = LUTRIS_HONESTY.format(name=suggestion.lutris.name)
        else:
            self.setup_row.set_title("Set it up with Bottles")
            subtitle = HONESTY
        if helper_installed is False:
            subtitle += f" Porch installs {helper} first, from Flathub."
        self.setup_row.set_subtitle(GObject.markup_escape_text(subtitle))
        self.setup_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [f"Set up {name} with {helper}"]
        )
        # The main choice when there's nothing made for Linux.
        if suggestion.native or suggestion.alternatives:
            self.setup_button.remove_css_class("suggested-action")
        else:
            self.setup_button.add_css_class("suggested-action")

    def rows(self) -> list[Adw.ActionRow]:
        return list(self._rows)
