# SPDX-License-Identifier: GPL-3.0-or-later
"""Full-window messages the install window shows instead of the wizard."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gtk

from porch.core.errors import PorchError
from porch.core.inspect import AppReport
from porch.core.preflight import ExistingInstall, InstallStatus
from porch.gui.widgets import label, scrolled


class ErrorView(Gtk.Box):
    """A plain-language error with a "Show details" expander."""

    __gtype_name__ = "PorchErrorView"

    def __init__(self, on_close: Callable[[], None], on_retry: Callable[[], None]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        icon = Gtk.Image(icon_name="dialog-error-symbolic", pixel_size=96)
        icon.add_css_class("error")
        self.message = label("", "title-2", xalign=0.5)
        self.hint = label("", "dim-label", xalign=0.5)
        self.details = label("", "monospace", "caption", selectable=True)
        self.expander = Gtk.Expander(label="Show _details", use_underline=True)
        self.expander.set_child(self.details)
        for widget in (icon, self.message, self.hint, self.expander):
            box.append(widget)
        self.append(scrolled(box))

        buttons = Gtk.Box(
            spacing=6,
            halign=Gtk.Align.END,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        close = Gtk.Button(label="_Close", use_underline=True)
        close.connect("clicked", lambda *_args: on_close())
        buttons.append(close)
        self.retry_button = Gtk.Button(label="_Try Again", use_underline=True)
        self.retry_button.add_css_class("suggested-action")
        self.retry_button.connect("clicked", lambda *_args: on_retry())
        buttons.append(self.retry_button)
        self.append(Gtk.Separator())
        self.append(buttons)

    def show_error(self, error: PorchError, hint: str = "", can_retry: bool = True) -> None:
        self.message.set_label(error.message)
        self.hint.set_label(hint)
        self.hint.set_visible(bool(hint))
        self.details.set_label(error.details or "No further details.")
        self.expander.set_visible(bool(error.details))
        self.retry_button.set_visible(can_retry)


class AlreadyInstalledView(Gtk.Box):
    """The app is already installed: offer Open, and Update when there is one."""

    __gtype_name__ = "PorchAlreadyInstalledView"

    def __init__(self, on_open: Callable[[], None], on_update: Callable[[], None]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.status_page = Adw.StatusPage(icon_name="emblem-ok-symbolic", vexpand=True)
        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        self.open_button = Gtk.Button(label="_Open", use_underline=True)
        self.open_button.add_css_class("pill")
        self.open_button.connect("clicked", lambda *_args: on_open())
        self.update_button = Gtk.Button(label="_Update", use_underline=True)
        self.update_button.add_css_class("pill")
        self.update_button.add_css_class("suggested-action")
        self.update_button.connect("clicked", lambda *_args: on_update())
        buttons.append(self.open_button)
        buttons.append(self.update_button)
        self.status_page.set_child(buttons)
        self.append(self.status_page)

    def show(self, report: AppReport, existing: ExistingInstall) -> None:
        name = report.display_name
        installed = existing.installed_version
        self.update_button.set_visible(existing.status == InstallStatus.UPDATE_AVAILABLE)
        # Porch can start Flatpak apps and AppImages; a .deb's program it can't find.
        self.open_button.set_visible(not report.ref.is_runtime and not report.is_deb)
        if existing.status == InstallStatus.OLDER_FILE:
            self.status_page.set_icon_name("dialog-information-symbolic")
            self.status_page.set_title(f"A newer {name} is already installed")
            self.status_page.set_description(
                f"You have version {installed}; this file contains the older version "
                f"{existing.file_version}. Porch won't replace a newer version with an older one."
            )
        elif existing.status == InstallStatus.UPDATE_AVAILABLE:
            self.status_page.set_icon_name("software-update-available-symbolic")
            self.status_page.set_title(f"{name} is already installed")
            self.status_page.set_description(
                "An update is available. Update now, or open the app as it is."
            )
        else:
            self.status_page.set_icon_name("emblem-ok-symbolic")
            self.status_page.set_title(f"{name} is already installed")
            version = f" (version {installed})" if installed else ""
            note = (
                ""
                if existing.status == InstallStatus.UP_TO_DATE
                else (" Porch couldn't check for updates.")
            )
            self.status_page.set_description(f"It's ready to use{version}.{note}")
