# SPDX-License-Identifier: GPL-3.0-or-later
"""The install wizard window, wired to porch.core.

The GUI holds no Flatpak logic: it calls ``inspect_file``,
``estimate_install_plan``, ``FlatpakInstaller`` and ``launch`` from
``porch.core`` and only decides what to show.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from porch.core.appimage import AppImageInstaller, fuse_status
from porch.core.appstream import http_get
from porch.core.config import load_settings
from porch.core.deb import check_compatibility, find_flathub_alternative
from porch.core.detect import load_source
from porch.core.download import fetch_flatpakref, flathub_ref_url
from porch.core.errors import CancelledError, PorchError, as_porch_error
from porch.core.inspect import AppReport, inspect_file
from porch.core.installer import (
    SYSTEM,
    Callbacks,
    FlatpakInstaller,
    InstallPlan,
    InstallState,
    ProgressInfo,
    RemoteRequest,
    estimate_install_plan,
    exported_desktop_file,
    launch,
)
from porch.core.log import get_logger
from porch.core.preflight import (
    ExistingInstall,
    InstallStatus,
    OfflineError,
    classify_existing,
    is_online,
    require_online,
)
from porch.core.shortcuts import add_desktop_shortcut
from porch.core.windows import (
    FlathubApp,
    Suggestion,
    flatpak_app_installed,
    open_bottles,
    suggest,
)
from porch.core.wine import (
    BOTTLES_ID,
    LUTRIS_ID,
    BottlesInstaller,
    BottlesNotReadyError,
    install_with_lutris,
)
from porch.gui.application import add_window_actions, menu_button
from porch.gui.dialogs import confirm
from porch.gui.pages import (
    APPIMAGE_BODY,
    APPIMAGE_HEADING,
    UNSIGNED_BUNDLE_BODY,
    UNSIGNED_BUNDLE_HEADING,
    DebWarningPage,
    FinishedPage,
    FusePage,
    InstallingPage,
    PermissionsPage,
    SummaryPage,
    WarningPage,
    WelcomePage,
)
from porch.gui.status_views import AlreadyInstalledView, ErrorView
from porch.gui.tasks import ask_from_thread, on_main, run_in_thread
from porch.gui.widgets import label
from porch.gui.windows_view import WindowsHelpView
from porch.gui.wizard import Wizard, WizardPage

log = get_logger("gui")

DEFAULT_SIZE = (640, 600)
MIN_SIZE = (360, 400)


def _ignore(_exc: BaseException) -> None:
    """For background lookups whose failure just means "show less"."""


class InstallWindow(Adw.ApplicationWindow):
    __gtype_name__ = "PorchInstallWindow"

    def __init__(
        self,
        application: Adw.Application | None,
        path: str | None = None,
        report: AppReport | None = None,
        installer: FlatpakInstaller | None = None,
        inspector: Callable[[str], AppReport] | None = None,
        estimator: Callable | None = None,
        launcher: Callable[[str], None] | None = None,
        online_check: Callable[[str], bool] | None = None,
        check_existing: bool = True,
        appimage_installer: AppImageInstaller | None = None,
        deb_installer=None,
        alternative_finder: Callable | None = None,
        bottles_check: Callable[[], bool] | None = None,
        url: str | None = None,
        windows_installer: BottlesInstaller | None = None,
        lutris_starter: Callable | None = None,
    ):
        super().__init__(application=application, title="Porch")
        self.set_default_size(*DEFAULT_SIZE)
        self.set_size_request(*MIN_SIZE)
        self.path = path
        self.report: AppReport | None = None
        self.installer = installer or FlatpakInstaller()
        self.inspector = inspector or inspect_file
        self.estimator = estimator or estimate_install_plan
        self.appimages = appimage_installer or AppImageInstaller()
        self.debs = deb_installer
        self.alternative_finder = alternative_finder or find_flathub_alternative
        self.alternative = None
        # helper_check(app_id): is Bottles / Lutris installed? (bottles_check: for tests)
        self.helper_check = (
            (lambda _app_id: bottles_check()) if bottles_check else flatpak_app_installed
        )
        self.bottles = windows_installer or BottlesInstaller()
        self.lutris_starter = lutris_starter or install_with_lutris
        self.suggestion: Suggestion | None = None
        self.windows_entry = None  # what BottlesInstaller set up
        self.launcher = launcher or self._default_launch
        self.plan: InstallPlan | None = None
        self.cancellable: Gio.Cancellable | None = None
        self.warnings: list[str] = []
        self.busy = False
        self.online_check = online_check or is_online
        self.check_existing = check_existing
        self.mode = "install"  # or "update"
        self.existing: ExistingInstall | None = None

        self.welcome = WelcomePage()
        self.permissions = PermissionsPage()
        self.summary = SummaryPage()
        self.installing = InstallingPage()
        self.finished = FinishedPage()
        self.unsigned_warning = WarningPage(UNSIGNED_BUNDLE_HEADING, UNSIGNED_BUNDLE_BODY)
        self.appimage_warning = WarningPage(
            APPIMAGE_HEADING, APPIMAGE_BODY, icon_name="security-low-symbolic"
        )
        self.fuse_page = FusePage()
        self.deb_warning = DebWarningPage()
        self.deb_warning.alternative_button.connect("clicked", self._use_alternative)
        self.wizard = Wizard(
            [self.welcome, self.permissions, self.summary, self.installing, self.finished]
        )
        self.wizard.connect("cancel-requested", lambda *_args: self.request_cancel())
        self.wizard.connect("finished", lambda *_args: self.close())
        self.wizard.connect("page-changed", self._on_page_changed)
        self.finished.launch_button.connect("clicked", self._on_launch)

        self.loading_label = label("Looking up the app…", "dim-label", xalign=0.5)
        loading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32)
        loading.append(self.spinner)
        loading.append(self.loading_label)

        self.error_view = ErrorView(self.close, self.retry)
        self.installed_view = AlreadyInstalledView(self._on_launch, self.start_update)
        self.windows_view = WindowsHelpView(self.open_flathub_app, self.start_windows_setup)

        self.root_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.root_stack.add_named(loading, "loading")
        self.root_stack.add_named(self.wizard, "wizard")
        self.root_stack.add_named(self.error_view, "error")
        self.root_stack.add_named(self.installed_view, "installed")
        self.root_stack.add_named(self.windows_view, "windows")

        header = Adw.HeaderBar()
        self.title_widget = Adw.WindowTitle(title="Porch", subtitle="App installer")
        header.set_title_widget(self.title_widget)
        header.pack_end(menu_button())
        add_window_actions(self)
        self.settings = load_settings()
        self.permissions.show_keys = self.settings.show_advanced
        self.error_view.expander.set_expanded(self.settings.show_advanced)
        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(self.root_stack)
        self.set_content(view)

        if report is not None:
            self.load_report(report)
        elif url is not None:
            self.load_url(url)
        elif path is not None:
            self.load_file(path)

    # --- loading ----------------------------------------------------------

    def load_file(self, path: str) -> None:
        self.root_stack.set_visible_child_name("loading")

        def work() -> AppReport:
            source = load_source(path)  # broken files fail here, before any network
            # Only app links (.flatpakref) need the internet just to look the app up.
            # .deb, AppImage and Windows files have no URL: checking "" made urllib
            # raise ValueError("unknown url type: ''") and Porch refused the file.
            if source.url and not source.is_bundle:
                require_online(source.url, online=self.online_check)
            return self.inspector(path)

        run_in_thread(work, self.load_report, self._load_failed)

    def _load_failed(self, exc: BaseException) -> None:
        log.warning("loading %s failed: %r", self.path, exc)
        error = as_porch_error(exc, "Porch couldn't open this file.")
        offline = isinstance(error, OfflineError)
        self.error_view.show_error(
            error,
            "Porch needs the internet to look up this app." if offline else "",
            can_retry=offline,
        )
        self.root_stack.set_visible_child_name("error")

    def load_url(self, url: str) -> None:
        """A web link to a .flatpakref (e.g. from the Windows helper)."""
        self.root_stack.set_visible_child_name("loading")
        self.loading_label.set_label("Downloading the app link…")

        def done(path):
            self.path = str(path)
            self.load_file(self.path)

        run_in_thread(lambda: fetch_flatpakref(url), done, self._load_failed)

    def load_report(self, report: AppReport) -> None:
        """Show the wizard, with the pages this kind of file needs."""
        self.report = report
        if report.is_windows:
            self._show_windows_help(report)
            return
        self.title_widget.set_subtitle(f"Installing {report.display_name}")
        self.welcome.set_report(report)
        self.permissions.set_permissions(report.permissions)
        self.summary.set_sizes(None, None, None)
        self.summary.set_location(self._location_text())
        self.finished.set_app_name(report.display_name)
        if report.is_deb:
            pages = self._prepare_deb(report)
            if pages is None:
                return
        elif report.is_appimage:
            pages = self._prepare_appimage(report)
        else:
            pages = self._prepare_flatpak(report)
        self.wizard.set_pages([self.welcome, *pages, self.summary, self.installing, self.finished])
        self.root_stack.set_visible_child_name("wizard")
        if report.icon_data:
            self._set_icon(report.icon_data)
        elif report.details.icon_url:
            run_in_thread(lambda: http_get(report.details.icon_url), self._set_icon, _ignore)
        if self.check_existing:
            run_in_thread(lambda: self._classify(report), self._show_existing, _ignore)

    def _show_windows_help(self, report: AppReport) -> None:
        self.title_widget.set_subtitle(report.display_name)
        suggestion = self.suggestion = suggest(report.ref)
        self.windows_view.show(suggestion)
        self.root_stack.set_visible_child_name("windows")
        helper = LUTRIS_ID if suggestion.lutris else BOTTLES_ID
        run_in_thread(
            lambda: self.helper_check(helper),
            lambda ok: self.windows_view.show(suggestion, ok),
            _ignore,
        )

    def start_windows_setup(self) -> None:
        """Set the Windows program up with Bottles or Lutris (the person just watches)."""
        if self.report is None or self.suggestion is None:
            return
        self.mode = "windows"
        lutris = self.suggestion.lutris
        name = lutris.name if lutris else self.report.display_name
        self.title_widget.set_subtitle(f"Setting up {name}")
        self.installing.heading.set_label("Setting up…")
        self.finished.set_app_name(name)
        self.wizard.set_pages([self.installing, self.finished])
        self.root_stack.set_visible_child_name("wizard")
        if not self.busy:  # set_pages doesn't always count as a page change
            self.start_install()

    def _prepare_deb(self, report: AppReport) -> list[WizardPage] | None:
        """Warning page and summary for a .deb, or ``None`` if it can't be installed here."""
        pkg = report.ref
        compat = check_compatibility(pkg)
        if not compat.ok:
            self.show_error(
                PorchError(compat.problems[0], "\n".join(compat.problems)), can_retry=False
            )
            return None
        self.deb_warning.set_package(pkg)
        run_in_thread(lambda: self.alternative_finder(pkg), self._set_alternative, _ignore)
        self.summary.set_sizes(0, pkg.installed_size, [])
        self.summary.download_row.set_subtitle("Possibly more, for packages it depends on")
        self.summary.runtime_row.set_title("Other packages it needs")
        self.summary.runtime_row.set_subtitle(", ".join(pkg.depends) or "None")
        self.summary.set_location("The whole system (needs an administrator password)")
        self.summary.desktop_row.set_visible(False)
        self.finished.launch_button.set_visible(False)
        return [self.deb_warning]

    def _prepare_appimage(self, report: AppReport) -> list[WizardPage]:
        self.summary.set_sizes(0, report.ref.size, [])
        self.summary.download_row.set_subtitle("Nothing to download")
        self.summary.runtime_row.set_subtitle("Nothing extra needed")
        self.summary.set_location(f"The folder {self.appimages.folder}, plus a menu entry")
        fuse = fuse_status(report.ref)
        if fuse.ok:
            return [self.appimage_warning]
        self.fuse_page.set_status(fuse)
        return [self.appimage_warning, self.fuse_page]

    def _prepare_flatpak(self, report: AppReport) -> list[WizardPage]:
        run_in_thread(
            lambda: self.estimator(report.ref, self.installer), self._set_plan, self._plan_failed
        )
        if report.unsigned_bundle:
            return [self.unsigned_warning, self.permissions]
        return [self.permissions]

    def _classify(self, report: AppReport) -> ExistingInstall:
        if report.is_deb or report.is_appimage:
            installer = self._debs() if report.is_deb else self.appimages
            entry = installer.installed(report.app_id)
            if entry is None:
                return ExistingInstall(InstallStatus.NOT_INSTALLED)
            state = InstallState(True, version=entry.version)
            return classify_existing(state, report.details.version or entry.version, True)
        state = self.installer.state(report.ref)
        return classify_existing(state, report.details.version, report.is_bundle)

    def _show_existing(self, existing: ExistingInstall) -> None:
        self.existing = existing
        if existing.status == InstallStatus.NOT_INSTALLED or self.busy:
            return
        self.installed_view.show(self.report, existing)
        self.root_stack.set_visible_child_name("installed")

    def start_update(self) -> None:
        """Update instead of installing (offered by the already-installed screen)."""
        self.mode = "update"
        name = self.report.display_name
        self.title_widget.set_subtitle(f"Updating {name}")
        self.installing.heading.set_label("Updating…")
        self.finished.set_app_name(name, updated=True)
        self.wizard.set_pages([self.installing, self.finished])
        self.root_stack.set_visible_child_name("wizard")

    def _location_text(self) -> str:
        if self.installer.path:
            return f"Folder {self.installer.path}"
        if self.installer.scope == SYSTEM:
            return "Everyone on this computer (needs an administrator password)"
        return "Just you (no password needed)"

    def _set_icon(self, data: bytes) -> None:
        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
        except GLib.Error:
            return
        self.welcome.set_icon(texture)

    def _set_plan(self, plan: InstallPlan) -> None:
        self.plan = plan
        runtimes = [op.name for op in plan.runtimes if op.ref != self.report.ref.ref_string]
        self.summary.set_sizes(plan.download_size, plan.installed_size, runtimes)
        if self.report.is_bundle and runtimes:
            self.summary.runtime_row.set_subtitle(
                "This app file doesn't include everything it needs. Porch will download "
                f"{', '.join(runtimes)} from the app's suggested source (usually Flathub). "
                "Other apps can share these."
            )

    def _plan_failed(self, _exc: BaseException) -> None:
        info = self.report.ref_info if self.report else None
        if info:
            self.summary.set_sizes(info.download_size, info.installed_size, [])
            self.summary.runtime_row.set_subtitle("Unknown (couldn't check)")
        else:
            self.summary.set_sizes(0, 0, [])
            self.summary.download_row.set_subtitle("Unknown")
            self.summary.disk_row.set_subtitle("Unknown")

    # --- installing -------------------------------------------------------

    def _on_page_changed(self, _wizard, _index: int) -> None:
        if self.wizard.current is self.installing and not self.busy:
            self.start_install()

    def start_install(self) -> None:
        assert self.report is not None
        self.busy = True
        self.warnings = []
        self.installing.set_property("ready", False)
        self.installing.set_progress(0.0, "Getting ready…")
        self.cancellable = Gio.Cancellable()
        callbacks = Callbacks(
            confirm_remote=self._confirm_remote_from_thread,
            progress=lambda info: on_main(self._show_progress, info),
            warning=lambda text: on_main(self.warnings.append, text),
        )
        ref, cancellable = self.report.ref, self.cancellable

        def simple_progress(fraction: float, text: str) -> None:
            """For the .deb and AppImage installers, which report (fraction, text)."""
            on_main(self._show_progress, ProgressInfo(fraction, text))

        def work():
            if ref.is_windows:
                return self._setup_windows(ref, callbacks, cancellable)
            if ref.is_deb:
                return self._debs().install(ref, progress=simple_progress, cancellable=cancellable)
            if ref.is_appimage:
                return self.appimages.install(
                    ref,
                    no_fuse=self.fuse_page.no_fuse,
                    progress=simple_progress,
                    cancellable=cancellable,
                )
            if self.mode == "update" and not ref.is_bundle:
                return self.installer.update(ref, callbacks, cancellable)
            # A newer bundle updates by replacing the installed copy.
            reinstall = self.mode == "update"
            return self.installer.install(ref, callbacks, cancellable, reinstall=reinstall)

        run_in_thread(work, self._install_done, self._install_failed)

    def _setup_windows(self, program, callbacks: Callbacks, cancellable):
        """In a worker thread: get Bottles/Lutris if needed, then let it do the work."""
        lutris = self.suggestion.lutris
        helper_id, helper = (LUTRIS_ID, "Lutris") if lutris else (BOTTLES_ID, "Bottles")
        # Getting the helper is the first part of the bar, the setup itself the rest.
        share = 0.0 if self.helper_check(helper_id) else (0.9 if lutris else 0.4)
        if share:
            on_main(self._show_progress, ProgressInfo(0.0, f"Getting {helper} from Flathub"))
            require_online(flathub_ref_url(helper_id), online=self.online_check)
            helper_ref = load_source(fetch_flatpakref(flathub_ref_url(helper_id)))
            if self.installer.state(helper_ref).installed:
                share = 0.0  # installed somewhere helper_check didn't look (custom folder)
            else:
                outer = callbacks.progress

                def scaled(info: ProgressInfo) -> None:
                    outer(ProgressInfo(info.fraction * share, f"Getting {helper}", info.status))

                helper_callbacks = Callbacks(
                    confirm_remote=callbacks.confirm_remote,
                    progress=scaled,
                    warning=callbacks.warning,
                )
                self.installer.install(helper_ref, helper_callbacks, cancellable)
        if lutris:
            on_main(self._show_progress, ProgressInfo(0.95, f"Starting Lutris for {lutris.name}"))
            self.lutris_starter(lutris)
            return lutris

        def progress(fraction: float, text: str) -> None:
            on_main(self._show_progress, ProgressInfo(share + fraction * (1 - share), text))

        if not program.product_name and self.suggestion.windows_name:
            program.product_name = self.suggestion.windows_name  # not "npp.8.6.Installer"

        return self.bottles.install(program, progress=progress, cancellable=cancellable)

    def _windows_done(self, result) -> None:
        self.windows_entry = None
        if self.suggestion and result is self.suggestion.lutris:
            self.finished.status_page.set_title(f"Lutris is setting up {result.name}")
            self.finished.status_page.set_description(
                "Follow the steps in the Lutris window. When it's done, "
                f"{result.name} is in your app menu."
            )
            self.finished.launch_button.set_visible(False)
            return
        self.windows_entry = result
        launchers = result.extra.get("launchers", [])
        self.finished.launch_button.set_visible(True)
        if launchers:
            self.finished.set_app_name(result.name)
            names = ", ".join(launcher["name"] for launcher in launchers)
            self.finished.status_page.set_description(
                f"It's in your app menu ({names}), just like your other apps. It runs in its "
                "own Windows space, and Installed Apps can remove it again."
            )
            self.finished.launch_button.set_label("_Launch now")
        else:
            self.finished.status_page.set_title(f"The {result.name} installer has finished")
            self.finished.status_page.set_description(
                "Porch didn't find what it installed yet. If the installer is still open, "
                "finish it, then press Check Again."
            )
            self.finished.launch_button.set_label("_Check Again")

    def _rescan_windows(self) -> None:
        app_id = self.windows_entry.app_id
        self.finished.launch_button.set_sensitive(False)

        def done(entry) -> None:
            self.finished.launch_button.set_sensitive(True)
            self._windows_done(entry)

        def failed(exc) -> None:
            self.finished.launch_button.set_sensitive(True)
            self.finished.set_warnings([str(exc)])

        run_in_thread(lambda: self.bottles.rescan(app_id), done, failed)

    def _confirm_remote_from_thread(self, request: RemoteRequest) -> bool:
        def ask(reply):
            what = "the shared parts this app needs" if request.for_runtime else "this app"
            confirm(
                self,
                f"Add the source “{request.name}”?",
                f"To get {what}, Porch needs to add “{request.name}” ({request.url}) to the "
                "list of places this computer installs apps from.",
                "_Add Source",
                reply,
            )

        return ask_from_thread(ask)

    def _show_progress(self, info: ProgressInfo) -> None:
        self.installing.set_progress(info.fraction, info.status, info.detail)

    def _install_done(self, result) -> None:
        self.busy = False
        self.cancellable = None
        if self.report is not None and self.report.is_windows:
            self._windows_done(result)
            self.installing.set_progress(1.0, "Done")
            self.installing.set_property("ready", True)
            self.finished.set_warnings(self.warnings)
            self.wizard.go_to_page(self.finished)
            return
        if self.summary.add_to_desktop and self.report is not None and not self.report.is_deb:
            try:
                if self.report.is_appimage:
                    desktop = Path(result.desktop_file)
                else:
                    desktop = exported_desktop_file(self.report.app_id, self.installer)
                if desktop:
                    add_desktop_shortcut(desktop)
            except (OSError, PorchError) as exc:
                self.warnings.append(f"The desktop shortcut couldn't be created: {exc}")
        self.installing.set_progress(1.0, "Done")
        self.installing.set_property("ready", True)
        self.finished.set_warnings(self.warnings)
        self.wizard.go_to_page(self.finished)

    def _install_failed(self, exc: BaseException) -> None:
        log.warning("install failed: %r", exc)
        self.busy = False
        user_cancelled = self.cancellable is not None and self.cancellable.is_cancelled()
        self.cancellable = None
        if isinstance(exc, CancelledError) and user_cancelled:
            self.close()
            return
        if isinstance(exc, BottlesNotReadyError):
            # Bottles downloads its Windows tools on its first start; only it can do that.
            try:
                open_bottles()
            except PorchError as open_exc:
                log.warning("couldn't open Bottles: %r", open_exc)
            self.show_error(
                exc,
                hint=(
                    "Porch opened Bottles for you. Go through its welcome steps (it downloads "
                    "what it needs to run Windows programs), close it, then press Try Again."
                ),
            )
            return
        if self.mode == "windows":
            self.show_error(
                as_porch_error(exc, "The Windows program couldn't be set up."),
                can_retry=not isinstance(exc, CancelledError),
            )
            return
        self.show_error(
            as_porch_error(exc, "Something went wrong while installing."),
            hint="Nothing was changed on your computer.",
            can_retry=not isinstance(exc, CancelledError),
        )

    def show_error(self, error: PorchError, hint: str = "", can_retry: bool = True) -> None:
        self.error_view.show_error(error, hint, can_retry and self.report is not None)
        self.root_stack.set_visible_child_name("error")

    def retry(self) -> None:
        if self.report is None:
            if self.path:
                self.load_file(self.path)
            return
        self.root_stack.set_visible_child_name("wizard")
        if self.mode in ("update", "windows"):
            self.wizard.go_to_page(self.installing)
            self.start_install()
        else:
            self.wizard.go_to_page(self.summary)

    # --- cancel / finish ----------------------------------------------------

    def request_cancel(self) -> None:
        if not self.busy:
            self.close()
            return

        def answered(stop: bool) -> None:
            if stop and self.cancellable is not None:
                self.installing.set_progress(self.installing.progress.get_fraction(), "Stopping…")
                self.cancellable.cancel()

        confirm(
            self,
            "Stop installing?",
            "Anything downloaded so far will be cleaned up.",
            "_Stop Installing",
            answered,
            no_label="_Keep Installing",
            destructive=True,
        )

    def do_close_request(self) -> bool:
        if self.busy:
            self.request_cancel()
            return True  # keep the window open until the transaction stops
        return False

    def _debs(self):
        if self.debs is None:
            from porch.core.packagekit import DebInstaller

            self.debs = DebInstaller()
        return self.debs

    def _set_alternative(self, alt) -> None:
        self.alternative = alt
        self.deb_warning.set_alternative(alt)

    def _use_alternative(self, _button=None) -> None:
        """Open the Flathub version in a new Porch window instead of the .deb."""
        if self.alternative is not None:
            self.open_flathub_app(FlathubApp(self.alternative.app_id, self.alternative.name))

    def open_flathub_app(self, app: FlathubApp) -> None:
        """Replace this window with an install wizard for a Flathub app."""
        replacement = InstallWindow(
            self.get_application(), url=flathub_ref_url(app.flathub), installer=self.installer
        )
        replacement.present()
        self.close()

    def _default_launch(self, app_id: str) -> None:
        if self.windows_entry is not None:
            self.bottles.launch(self.windows_entry.app_id)
        elif self.report is not None and self.report.is_appimage:
            self.appimages.launch(app_id)
        else:
            launch(app_id, self.installer)

    def _on_launch(self, _button=None) -> None:
        if self.report is None:
            return
        if self.windows_entry is not None and not self.windows_entry.extra.get("launchers"):
            self._rescan_windows()
            return
        app_id = self.report.app_id
        run_in_thread(
            lambda: self.launcher(app_id),
            lambda _r: self.close(),
            lambda exc: self.show_error(
                as_porch_error(exc, "The app couldn't be started."), can_retry=False
            ),
        )
