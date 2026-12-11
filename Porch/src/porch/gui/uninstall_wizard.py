# SPDX-License-Identifier: GPL-3.0-or-later
"""The uninstall wizard: confirm → progress → done (with optional cleanup)."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gio, GLib, Gtk

from porch.core.errors import CancelledError, PorchError, as_porch_error
from porch.core.installed import (
    InstalledApp,
    UnusedRuntime,
    app_data_dir,
    app_data_size,
    delete_app_data,
    find_unused_runtimes,
)
from porch.core.installer import Callbacks, FlatpakInstaller, ProgressInfo
from porch.core.log import get_logger
from porch.core.units import format_size, plural
from porch.gui.pages import InstallingPage
from porch.gui.tasks import on_main, run_in_thread
from porch.gui.widgets import app_icon, label, scrolled
from porch.gui.wizard import Wizard, WizardPage

log = get_logger("gui.uninstall")


class ConfirmUninstallPage(WizardPage):
    __gtype_name__ = "PorchConfirmUninstallPage"
    title = "Confirm"
    next_label = "_Uninstall"

    def __init__(self, app: InstalledApp):
        super().__init__()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.append(app_icon(app, 96))
        box.append(label(f"Uninstall {app.name}?", "title-2", xalign=0.5))
        box.append(
            label(
                "The app will be removed from this computer. You can install it again later.",
                "dim-label",
                xalign=0.5,
            )
        )
        group = Adw.PreferencesGroup()
        self.delete_data = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        self.data_row = Adw.ActionRow(
            title="Also delete my saved data for this app",
            subtitle=(
                "Settings, documents and other files the app kept for you. "
                "Leave this off if you might install the app again."
            ),
            activatable_widget=self.delete_data,
            subtitle_lines=0,
        )
        self.data_row.add_prefix(self.delete_data)
        group.add(self.data_row)
        self.data_group = group
        group.set_visible(app.kind == "flatpak")
        box.append(group)
        self.append(scrolled(box))

    def set_data_size(self, size: int, path: str) -> None:
        if size:
            self.data_row.set_title(f"Also delete my saved data for this app ({format_size(size)})")
            self.data_row.set_subtitle(
                GLib.markup_escape_text(
                    f"Settings, documents and other files the app kept for you, in {path}. "
                    "Leave this off if you might install the app again."
                )
            )
        else:
            self.data_group.set_visible(False)


class UninstallDonePage(WizardPage):
    __gtype_name__ = "PorchUninstallDonePage"
    title = "Done"
    next_label = "_Close"
    can_go_back = False
    can_cancel = False

    def __init__(self, app: InstalledApp, on_cleanup: Callable[[], None]):
        super().__init__()
        self.status_page = Adw.StatusPage(
            icon_name="user-trash-symbolic",
            vexpand=True,
            title=f"{app.name} was removed",
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
        self.cleanup_label = label("", xalign=0.5)
        self.cleanup_button = Gtk.Button(
            label="_Remove Them", use_underline=True, halign=Gtk.Align.CENTER
        )
        self.cleanup_button.add_css_class("pill")
        self.cleanup_button.connect("clicked", lambda *_args: on_cleanup())
        box.append(self.cleanup_label)
        box.append(self.cleanup_button)
        self.cleanup_box = box
        box.set_visible(False)
        self.status_page.set_child(box)
        self.append(self.status_page)

    def offer_cleanup(self, unused: list[UnusedRuntime]) -> None:
        if not unused:
            self.cleanup_box.set_visible(False)
            return
        total = sum(u.installed_size for u in unused)
        self.cleanup_label.set_label(
            f"{plural(len(unused), 'shared part')} that no app uses any more can be "
            f"removed to free {format_size(total)}."
        )
        self.cleanup_box.set_visible(True)


class UninstallWindow(Adw.Window):
    __gtype_name__ = "PorchUninstallWindow"

    def __init__(
        self,
        parent: Gtk.Window | None,
        app: InstalledApp,
        installer: FlatpakInstaller,
        remover: Callable | None = None,
        data_remover: Callable[[str], int] | None = None,
        unused_finder: Callable | None = None,
    ):
        super().__init__(
            title=f"Uninstall {app.name}",
            modal=parent is not None,
            transient_for=parent,
        )
        self.set_default_size(520, 520)
        self.app = app
        self.installer = installer
        self.remover = remover or self._default_remover
        self.data_remover = data_remover or delete_app_data
        self.unused_finder = unused_finder or find_unused_runtimes
        self.unused: list[UnusedRuntime] = []
        self.busy = False
        self.removed = False

        self.confirm_page = ConfirmUninstallPage(app)
        self.progress_page = InstallingPage()
        self.progress_page.title = "Removing"
        self.progress_page.heading.set_label("Removing…")
        self.progress_page.can_cancel = False
        self.done_page = UninstallDonePage(app, self.cleanup)
        self.wizard = Wizard([self.confirm_page, self.progress_page, self.done_page])
        self.wizard.connect("cancel-requested", lambda *_args: self.close())
        self.wizard.connect("finished", lambda *_args: self.close())
        self.wizard.connect("page-changed", self._on_page_changed)

        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        view.set_content(self.wizard)
        self.set_content(view)

        if app.kind == "flatpak":
            run_in_thread(
                lambda: app_data_size(app.app_id),
                lambda size: self.confirm_page.set_data_size(size, str(app_data_dir(app.app_id))),
                lambda _e: None,
            )

    def _default_remover(self, app: InstalledApp, callbacks: Callbacks, cancellable):
        if app.kind == "flatpak":
            return self.installer.remove(app.app_id, callbacks, cancellable, branch=app.branch)
        if app.kind == "appimage":
            from porch.core.appimage import AppImageInstaller

            callbacks.progress(ProgressInfo(0.5, f"Removing {app.name}"))
            return AppImageInstaller().uninstall(app.app_id)
        if app.kind == "windows":
            from porch.core.wine import BottlesInstaller

            callbacks.progress(ProgressInfo(0.5, f"Removing {app.name} and its Windows space"))
            return BottlesInstaller().uninstall(app.app_id)
        if app.kind == "deb":
            from porch.core.packagekit import DebInstaller

            return DebInstaller().uninstall(
                app.app_id,
                progress=lambda f, t: callbacks.progress(ProgressInfo(f, t)),
                cancellable=cancellable,
            )
        raise PorchError(f"Porch can't remove {app.kind_label} apps yet.")

    def _on_page_changed(self, *_args) -> None:
        if self.wizard.current is self.progress_page and not self.busy and not self.removed:
            self.start()

    def start(self) -> None:
        self.busy = True
        self.progress_page.set_property("ready", False)
        delete_data = self.confirm_page.delete_data.get_active()
        callbacks = Callbacks(progress=lambda info: on_main(self._progress, info))
        app = self.app

        def work():
            self.remover(app, callbacks, Gio.Cancellable())
            freed = self.data_remover(app.app_id) if delete_data else 0
            unused = self.unused_finder(self.installer) if app.kind == "flatpak" else []
            return freed, unused

        run_in_thread(work, self._done, self._failed)

    def _progress(self, info: ProgressInfo) -> None:
        self.progress_page.set_progress(info.fraction, info.status, info.detail)

    def _done(self, result) -> None:
        self.busy = False
        self.removed = True
        _freed, self.unused = result
        self.done_page.offer_cleanup(self.unused)
        self.progress_page.set_property("ready", True)
        self.wizard.go_to_page(self.done_page)

    def _failed(self, exc: BaseException) -> None:
        self.busy = False
        log.warning("uninstall failed: %r", exc)
        error = as_porch_error(exc, "The app couldn't be removed.")
        self.done_page.status_page.set_icon_name("dialog-error-symbolic")
        self.done_page.status_page.set_title(error.message)
        self.done_page.status_page.set_description(GLib.markup_escape_text(error.details))
        self.progress_page.set_property("ready", True)
        self.wizard.go_to_page(self.done_page)

    def cleanup(self) -> None:
        refs = [u.ref for u in self.unused]
        self.done_page.cleanup_button.set_sensitive(False)
        self.done_page.cleanup_label.set_label("Removing unused shared parts…")

        def finished(_r):
            self.done_page.cleanup_label.set_label("Done, the unused shared parts were removed.")
            self.done_page.cleanup_button.set_visible(False)

        def failed(exc):
            if isinstance(exc, CancelledError):
                return
            self.done_page.cleanup_label.set_label(f"They couldn't be removed: {exc}")

        run_in_thread(lambda: self.installer.remove_refs(refs, Callbacks(), None), finished, failed)

    def do_close_request(self) -> bool:
        return self.busy  # can't close mid-removal
