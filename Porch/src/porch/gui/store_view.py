# SPDX-License-Identifier: GPL-3.0-or-later
"""The "Find Apps" tab: search Flathub, then install through the normal wizard."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from porch.core.appstream import http_get
from porch.core.errors import PorchError
from porch.core.log import get_logger
from porch.core.preflight import OfflineError
from porch.core.store import StoreApp, search_apps
from porch.gui.tasks import run_in_thread
from porch.gui.widgets import scrolled

log = get_logger("gui.store")

ICON_SIZE = 48


class StoreRow(Adw.ActionRow):
    __gtype_name__ = "PorchStoreRow"

    def __init__(self, app: StoreApp, installed: bool, on_install: Callable[[StoreApp], None]):
        super().__init__(title=GObject.markup_escape_text(app.name), subtitle_lines=2)
        self.app = app
        subtitle = app.summary
        if app.developer:
            subtitle = f"{subtitle}\nby {app.developer}" if subtitle else f"by {app.developer}"
        self.set_subtitle(GObject.markup_escape_text(subtitle))
        self.icon = Gtk.Image(icon_name="application-x-executable", pixel_size=ICON_SIZE)
        self.add_prefix(self.icon)
        if app.verified:
            badge = Gtk.Image(icon_name="verified-checkmark-symbolic", valign=Gtk.Align.CENTER)
            badge.set_tooltip_text("Verified: Flathub checked who publishes this app")
            badge.update_property([Gtk.AccessibleProperty.LABEL], ["Verified"])
            self.add_suffix(badge)
        if installed:
            done = Gtk.Label(label="Installed", valign=Gtk.Align.CENTER)
            done.add_css_class("dim-label")
            self.add_suffix(done)
            self.install_button = None
        else:
            button = Gtk.Button(label="_Install", use_underline=True, valign=Gtk.Align.CENTER)
            button.add_css_class("suggested-action")
            button.update_property([Gtk.AccessibleProperty.LABEL], [f"Install {app.name}"])
            button.connect("clicked", lambda *_args: on_install(app))
            self.add_suffix(button)
            self.install_button = button

    def set_icon_data(self, data: bytes) -> None:
        try:
            self.icon.set_from_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        except GLib.Error:
            pass


class StoreView(Gtk.Box):
    """Search box on top; below it a hint, a spinner, the results, or a problem."""

    __gtype_name__ = "PorchStoreView"

    def __init__(
        self,
        on_install: Callable[[StoreApp], None],
        installed_ids: Callable[[], set[str]] = set,
        search: Callable[[str], list[StoreApp]] = search_apps,
        fetch_icon: Callable[[str], bytes] = http_get,
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.on_install = on_install
        self.installed_ids = installed_ids
        self.search = search
        self.fetch_icon = fetch_icon
        self.results: list[StoreApp] = []
        self._generation = 0  # only the newest search may fill the list

        self.entry = Gtk.SearchEntry(
            placeholder_text="Search for apps on Flathub", hexpand=True, search_delay=400
        )
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], ["Search for apps"])
        self.entry.connect("search-changed", lambda *_args: self.run_search())
        self.entry.connect("activate", lambda *_args: self.run_search())
        entry_clamp = Adw.Clamp(maximum_size=720, child=self.entry)
        entry_clamp.set_margin_top(12)
        entry_clamp.set_margin_start(12)
        entry_clamp.set_margin_end(12)
        self.append(entry_clamp)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")

        self.start_page = Adw.StatusPage(
            icon_name="system-software-install-symbolic",
            title="Find apps",
            description=(
                "Type the name of an app, or what you want to do (“photo editor”, "
                "“music”). Apps come from Flathub, the main app store for Linux."
            ),
        )
        self.no_results = Adw.StatusPage(icon_name="system-search-symbolic", title="No apps found")
        self.problem_page = Adw.StatusPage(icon_name="network-offline-symbolic")
        retry = Gtk.Button(label="_Try Again", use_underline=True, halign=Gtk.Align.CENTER)
        retry.add_css_class("pill")
        retry.connect("clicked", lambda *_args: self.run_search())
        self.problem_page.set_child(retry)
        spinner = Gtk.Spinner(
            spinning=True,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
            width_request=32,
            height_request=32,
        )
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_named(self.start_page, "start")
        self.stack.add_named(spinner, "loading")
        self.stack.add_named(scrolled(self.list_box, 720), "list")
        self.stack.add_named(self.no_results, "no-results")
        self.stack.add_named(self.problem_page, "problem")
        self.append(self.stack)

    def focus_search(self) -> None:
        self.entry.grab_focus()

    # --- searching ----------------------------------------------------------

    def run_search(self) -> None:
        query = self.entry.get_text().strip()
        self._generation += 1
        generation = self._generation
        if not query:
            self.results = []
            self.list_box.remove_all()
            self.stack.set_visible_child_name("start")
            return
        self.stack.set_visible_child_name("loading")
        run_in_thread(
            lambda: self.search(query),
            lambda apps: self._show_results(generation, query, apps),
            lambda exc: self._show_problem(generation, exc),
        )

    def _show_results(self, generation: int, query: str, apps: list[StoreApp]) -> None:
        if generation != self._generation:
            return  # the person kept typing; a newer search is on its way
        self.results = apps
        self.list_box.remove_all()
        if not apps:
            self.no_results.set_description(
                GLib.markup_escape_text(f"Nothing on Flathub matches “{query}”.")
            )
            self.stack.set_visible_child_name("no-results")
            return
        installed = self.installed_ids()
        for app in apps:
            row = StoreRow(app, app.app_id in installed, self.on_install)
            self.list_box.append(row)
            if app.icon_url:
                run_in_thread(
                    lambda url=app.icon_url: self.fetch_icon(url),
                    row.set_icon_data,
                    lambda _exc: None,
                )
        self.stack.set_visible_child_name("list")

    def _show_problem(self, generation: int, exc: BaseException) -> None:
        if generation != self._generation:
            return
        log.info("search failed: %r", exc)
        if isinstance(exc, OfflineError):
            self.problem_page.set_icon_name("network-offline-symbolic")
            self.problem_page.set_title("You're not connected to the internet")
            self.problem_page.set_description("Finding apps needs the internet.")
        else:
            self.problem_page.set_icon_name("dialog-warning-symbolic")
            self.problem_page.set_title("Porch couldn't search Flathub")
            message = exc.message if isinstance(exc, PorchError) else str(exc)
            self.problem_page.set_description(GLib.markup_escape_text(message))
        self.stack.set_visible_child_name("problem")

    def rows(self) -> list[StoreRow]:
        out, child = [], self.list_box.get_first_child()
        while child is not None:
            if isinstance(child, StoreRow):
                out.append(child)
            child = child.get_next_sibling()
        return out
