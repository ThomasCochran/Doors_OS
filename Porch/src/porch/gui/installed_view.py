# SPDX-License-Identifier: GPL-3.0-or-later
"""Porch's main window: "Installed Apps" (add or remove programs) and "Find Apps"."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, GLib, GObject, Gtk

from porch.core.installed import (
    InstalledApp,
    default_installers,
    filter_apps,
    list_installed,
)
from porch.core.installer import FlatpakInstaller
from porch.core.log import get_logger
from porch.core.preflight import add_flathub, flathub_configured
from porch.core.store import StoreApp
from porch.core.units import format_size, plural
from porch.gui.application import add_window_actions, menu_button
from porch.gui.dialogs import confirm
from porch.gui.store_view import StoreView
from porch.gui.tasks import run_in_thread
from porch.gui.uninstall_wizard import UninstallWindow
from porch.gui.widgets import app_icon, label, scrolled

log = get_logger("gui.installed")


class AppRow(Adw.ActionRow):
    __gtype_name__ = "PorchAppRow"

    def __init__(self, app: InstalledApp, on_uninstall: Callable[[InstalledApp], None]):
        super().__init__(title=GObject.markup_escape_text(app.name))
        self.app = app
        bits = [
            b
            for b in (
                app.version,
                format_size(app.installed_size) if app.installed_size else "",
                f"{app.kind_label}, {app.scope_label}",
            )
            if b
        ]
        self.set_subtitle(GObject.markup_escape_text(" · ".join(bits)))
        self.add_prefix(app_icon(app))
        button = Gtk.Button(label="_Uninstall", use_underline=True, valign=Gtk.Align.CENTER)
        button.add_css_class("destructive-action")
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Uninstall {app.name}"])
        button.connect("clicked", lambda *_args: on_uninstall(app))
        self.add_suffix(button)
        self.uninstall_button = button


class InstalledAppsWindow(Adw.ApplicationWindow):
    """Shown when Porch is opened without a file."""

    __gtype_name__ = "PorchInstalledAppsWindow"

    def __init__(
        self,
        application: Adw.Application | None,
        installer: FlatpakInstaller | None = None,
        lister: Callable[[], list[InstalledApp]] | None = None,
        installers: list[FlatpakInstaller] | None = None,
    ):
        super().__init__(application=application, title="Porch")
        self.set_default_size(720, 640)
        self.set_size_request(360, 400)
        self.installer = installer or FlatpakInstaller()
        self.installers = installers
        self.lister = lister or (lambda: list_installed(self.installers or default_installers()))
        self.apps: list[InstalledApp] = []

        header = Adw.HeaderBar()
        self.view_stack = Adw.ViewStack()
        self.title_widget = Adw.ViewSwitcher(
            stack=self.view_stack, policy=Adw.ViewSwitcherPolicy.WIDE
        )
        header.set_title_widget(self.title_widget)
        open_button = Gtk.Button(label="_Open App File…", use_underline=True)
        open_button.connect("clicked", self._on_open)
        header.pack_start(open_button)
        self.search_button = Gtk.ToggleButton(icon_name="system-search-symbolic")
        self.search_button.set_tooltip_text("Search")
        self.search_button.update_property([Gtk.AccessibleProperty.LABEL], ["Search"])
        header.pack_end(menu_button())
        header.pack_end(self.search_button)

        self.search_entry = Gtk.SearchEntry(placeholder_text="Search installed apps", hexpand=True)
        self.search_entry.connect("search-changed", lambda *_args: self.refilter())
        self.search_bar = Gtk.SearchBar(child=self.search_entry)
        self.search_bar.connect_entry(self.search_entry)
        self.search_bar.set_key_capture_widget(self)
        self.search_button.bind_property(
            "active", self.search_bar, "search-mode-enabled", GObject.BindingFlags.BIDIRECTIONAL
        )

        self.flathub_banner = Adw.Banner(
            title="Flathub, the main app store for Linux, isn't set up yet",
            button_label="_Set Up",
        )
        self.flathub_banner.connect("button-clicked", self._on_setup_flathub)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        self.count_label = label("", "dim-label", "caption")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.append(self.count_label)
        content.append(self.list_box)

        self.empty_page = Adw.StatusPage(
            icon_name="system-software-install-symbolic",
            title="No apps yet",
            description=(
                "Find apps on the Find Apps tab, or double-click a downloaded app file "
                "to install it."
            ),
        )
        self.no_results = Adw.StatusPage(
            icon_name="system-search-symbolic", title="No matching apps"
        )
        spinner = Gtk.Spinner(
            spinning=True,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
            width_request=32,
            height_request=32,
        )
        self.stack = Gtk.Stack()
        self.stack.add_named(spinner, "loading")
        self.stack.add_named(scrolled(content, 720), "list")
        self.stack.add_named(self.empty_page, "empty")
        self.stack.add_named(self.no_results, "no-results")

        installed_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        installed_page.append(self.search_bar)
        installed_page.append(self.stack)
        self.store = StoreView(self.install_from_store, installed_ids=self.installed_ids)
        page = self.view_stack.add_titled(installed_page, "installed", "Installed Apps")
        page.set_icon_name("view-list-symbolic")
        page = self.view_stack.add_titled(self.store, "find", "Find Apps")
        page.set_icon_name("system-search-symbolic")
        self.view_stack.connect("notify::visible-child-name", self._on_tab_changed)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.add_top_bar(self.flathub_banner)
        view.set_content(self.view_stack)
        self.set_content(view)

        add_window_actions(
            self,
            open_file=lambda: self._on_open(None),
            search=self._on_search_shortcut,
        )
        self.refresh()
        run_in_thread(
            lambda: flathub_configured(self.installer),
            lambda ok: self.flathub_banner.set_revealed(not ok),
            lambda _e: None,
        )

    # --- list -------------------------------------------------------------

    def refresh(self) -> None:
        self.stack.set_visible_child_name("loading")
        run_in_thread(self.lister, self._set_apps, self._list_failed)

    def _list_failed(self, exc: BaseException) -> None:
        log.warning("listing apps failed: %r", exc)
        self.empty_page.set_title("Porch couldn't list your apps")
        self.empty_page.set_description(GLib.markup_escape_text(str(exc)))
        self.stack.set_visible_child_name("empty")

    def _set_apps(self, apps: list[InstalledApp]) -> None:
        self.apps = apps
        self.refilter()

    def refilter(self) -> None:
        self.list_box.remove_all()
        shown = filter_apps(self.apps, self.search_entry.get_text())
        for app in shown:
            self.list_box.append(AppRow(app, self.uninstall))
        if not self.apps:
            self.stack.set_visible_child_name("empty")
        elif not shown:
            self.stack.set_visible_child_name("no-results")
        else:
            total = len(self.apps)
            self.count_label.set_label(
                f"{len(shown)} of {total} apps"
                if len(shown) != total
                else f"{plural(total, 'app')} installed"
            )
            self.stack.set_visible_child_name("list")

    def rows(self) -> list[AppRow]:
        out, child = [], self.list_box.get_first_child()
        while child is not None:
            if isinstance(child, AppRow):
                out.append(child)
            child = child.get_next_sibling()
        return out

    # --- tabs -------------------------------------------------------------

    def show_tab(self, name: str) -> None:
        """``"installed"`` or ``"find"``."""
        self.view_stack.set_visible_child_name(name)

    def _on_tab_changed(self, *_args) -> None:
        finding = self.view_stack.get_visible_child_name() == "find"
        # Typing on the Installed tab filters the list; on Find Apps it goes to the search box.
        self.search_bar.set_key_capture_widget(None if finding else self)
        self.search_button.set_visible(not finding)
        if finding:
            self.store.focus_search()

    def _on_search_shortcut(self) -> None:
        if self.view_stack.get_visible_child_name() == "find":
            self.store.focus_search()
        else:
            self.search_button.set_active(not self.search_button.get_active())

    def installed_ids(self) -> set[str]:
        return {app.app_id for app in self.apps}

    # --- actions ----------------------------------------------------------

    def install_from_store(self, app: StoreApp) -> None:
        """Open the install wizard for a Flathub app found on the Find Apps tab."""
        from porch.gui.window import InstallWindow

        window = InstallWindow(self.get_application(), url=app.ref_url, installer=self.installer)
        window.set_transient_for(self)
        window.connect("close-request", lambda *_args: (self.refresh(), False)[1])
        window.present()

    def installer_for(self, app: InstalledApp) -> FlatpakInstaller:
        for inst in self.installers or default_installers():
            if inst.scope_key == app.scope:
                return inst
        return self.installer

    def uninstall(self, app: InstalledApp) -> None:
        window = UninstallWindow(self, app, self.installer_for(app))
        window.connect("close-request", lambda *_args: (self.refresh(), False)[1])
        window.present()

    def _on_open(self, _button) -> None:
        dialog = Gtk.FileDialog(title="Open an App File")
        dialog.open(self, None, self._on_opened)

    def _on_opened(self, dialog, result) -> None:
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return  # cancelled
        if file is not None and self.get_application() is not None:
            self.get_application().open([file], "")

    def _on_setup_flathub(self, _banner) -> None:
        def answered(yes: bool) -> None:
            if not yes:
                return
            run_in_thread(
                lambda: add_flathub(self.installer),
                lambda _r: self.flathub_banner.set_revealed(False),
                lambda exc: self.flathub_banner.set_title(
                    GLib.markup_escape_text(f"Flathub couldn't be set up: {exc}")
                ),
            )

        confirm(
            self,
            "Set up Flathub?",
            (
                "Flathub is where most Linux apps are published. Porch will add it to the "
                "list of places this computer installs apps from."
            ),
            "_Set Up",
            answered,
        )
