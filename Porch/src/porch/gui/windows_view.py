# SPDX-License-Identifier: GPL-3.0-or-later
""" "This is a Windows program. Here are your options." """

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, GObject, Gtk

from porch.core.windows import HONESTY, FlathubApp, Suggestion
from porch.gui.widgets import label, scrolled


class WindowsHelpView(Gtk.Box):
    __gtype_name__ = "PorchWindowsHelpView"

    def __init__(
        self,
        on_install: Callable[[FlathubApp], None],
        on_bottles: Callable[[], None],
        on_get_bottles: Callable[[], None],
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

        bottles = Adw.PreferencesGroup(title="Run the Windows program anyway")
        self.bottles_row = Adw.ActionRow(
            title="Run it with Bottles", subtitle=HONESTY, subtitle_lines=0
        )
        self.bottles_row.add_prefix(Gtk.Image(icon_name="applications-games-symbolic"))
        self.bottles_button = Gtk.Button(
            label="_Open with Bottles", use_underline=True, valign=Gtk.Align.CENTER
        )
        self.bottles_button.connect("clicked", lambda *_args: on_bottles())
        self.get_bottles_button = Gtk.Button(
            label="_Get Bottles", use_underline=True, valign=Gtk.Align.CENTER
        )
        self.get_bottles_button.connect("clicked", lambda *_args: on_get_bottles())
        self.bottles_row.add_suffix(self.bottles_button)
        self.bottles_row.add_suffix(self.get_bottles_button)
        bottles.add(self.bottles_row)
        box.append(bottles)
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

    def show(self, suggestion: Suggestion, bottles_installed: bool) -> None:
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
                f"Linux version of “{name}”. You can try running it with Bottles."
            )
        for alt in suggestion.alternatives:
            self.alt_group.add(self._app_row(alt, not suggestion.native))
        self.alt_group.set_visible(bool(suggestion.alternatives))
        if suggestion.native and suggestion.alternatives:
            self.alt_group.set_title("Other good choices")
        self.bottles_button.set_visible(bottles_installed)
        self.get_bottles_button.set_visible(not bottles_installed)

    def rows(self) -> list[Adw.ActionRow]:
        return list(self._rows)
