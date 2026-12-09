# SPDX-License-Identifier: GPL-3.0-or-later
"""The pages of the install wizard (the wizard picks which ones a file needs)."""

from __future__ import annotations

from gi.repository import Adw, GObject, Gtk

from porch.core.inspect import AppReport
from porch.core.permissions import Permission, Risk, grouped, overall_risk, summary_line
from porch.core.units import format_size, plural
from porch.gui.widgets import clear, label, scrolled
from porch.gui.wizard import WizardPage

RISK_ICONS = {
    Risk.HIGH: ("dialog-warning-symbolic", "error"),
    Risk.MEDIUM: ("dialog-warning-symbolic", "warning"),
    Risk.LOW: ("emblem-ok-symbolic", "success"),
}
RISK_WORDS = {Risk.HIGH: "High risk", Risk.MEDIUM: "Medium risk", Risk.LOW: "Low risk"}


class WelcomePage(WizardPage):
    """Icon, name, developer, short description."""

    __gtype_name__ = "PorchWelcomePage"
    title = "Welcome"

    def __init__(self):
        super().__init__()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.icon = Gtk.Image(icon_name="application-x-executable", pixel_size=128)
        self.icon.add_css_class("icon-dropshadow")
        self.name_label = label("", "title-1", xalign=0.5)
        self.developer_label = label("", "dim-label", xalign=0.5)
        self.verified = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, visible=False)
        badge_icon = Gtk.Image(icon_name="emblem-ok-symbolic")
        badge_icon.add_css_class("accent")
        self.verified.append(badge_icon)
        self.verified.append(label("Verified developer", "accent", "caption-heading", wrap=False))
        self.summary_label = label("", "title-4", xalign=0.5)
        self.description_label = label("", "body")
        self.source_label = label("", "dim-label", "caption", xalign=0.5)
        self.warnings_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)

        intro = label(
            (
                "Porch will guide you through installing this app. Nothing is "
                "installed until you press Install."
            ),
            "dim-label",
            xalign=0.5,
        )
        for widget in (
            self.icon,
            self.name_label,
            self.developer_label,
            self.verified,
            self.summary_label,
            self.source_label,
            self.warnings_box,
            self.description_label,
            intro,
        ):
            box.append(widget)
        self.append(scrolled(box))

    def set_report(self, report: AppReport) -> None:
        d = report.details
        self.name_label.set_label(report.display_name)
        self.developer_label.set_label(f"by {d.developer}")
        self.developer_label.set_visible(bool(d.developer))
        self.verified.set_visible(d.verified)
        self.summary_label.set_label(d.summary)
        self.summary_label.set_visible(bool(d.summary))
        description = d.description
        if len(description) > 700:
            description = description[:700].rsplit(" ", 1)[0] + "…"
        self.description_label.set_label(description)
        self.description_label.set_visible(bool(description))
        version = f"Version {d.version} · " if d.version else ""
        self.source_label.set_label(f"{version}From {report.source}")
        clear(self.warnings_box)
        warnings = [*report.eol_warnings, *report.warnings]
        for text in warnings:
            row = Gtk.Box(spacing=8)
            icon = Gtk.Image(icon_name="dialog-warning-symbolic", valign=Gtk.Align.START)
            icon.add_css_class("warning")
            row.append(icon)
            row.append(label(text, "warning"))
            self.warnings_box.append(row)
        self.warnings_box.set_visible(bool(warnings))

    def set_icon(self, paintable) -> None:
        self.icon.set_from_paintable(paintable)


class WarningPage(WizardPage):
    """A clear warning the person must acknowledge before going on."""

    __gtype_name__ = "PorchWarningPage"
    title = "Warning"

    def __init__(
        self,
        heading: str,
        body: str,
        checkbox: str = "I understand, continue anyway",
        icon_name: str = "dialog-warning-symbolic",
    ):
        super().__init__()
        self.set_property("ready", False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        icon = Gtk.Image(icon_name=icon_name, pixel_size=96)
        icon.add_css_class("warning")
        self.heading = label(heading, "title-2", xalign=0.5)
        self.body = label(body, xalign=0.0)
        self.check = Gtk.CheckButton(label=checkbox, use_underline=True)
        self.check.connect("toggled", lambda c: self.set_property("ready", c.get_active()))
        for widget in (icon, self.heading, self.body, self.check):
            box.append(widget)
        self.append(scrolled(box))


UNSIGNED_BUNDLE_HEADING = "This app file isn't signed"
UNSIGNED_BUNDLE_BODY = (
    "Porch can't check who made this file or whether someone changed it after it was "
    "made.\n\nThe app will still run in its sandbox with the permissions shown on the "
    "next page, but only continue if you downloaded it directly from the developer's "
    "own website."
)


APPIMAGE_HEADING = "AppImages aren't sandboxed"
APPIMAGE_BODY = (
    "Apps from Flathub run in a sandbox that limits what they can touch. AppImages don't: "
    "once started, this app can do anything you can, including reading, changing and "
    "deleting all of your files.\n\nOnly continue if you trust the people who made it "
    "and you downloaded it from their official website."
)


class FusePage(WizardPage):
    """FUSE is missing: explain, offer the no-FUSE fallback, show the real fix."""

    __gtype_name__ = "PorchFusePage"
    title = "FUSE"

    def __init__(self):
        super().__init__()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        icon = Gtk.Image(icon_name="dialog-information-symbolic", pixel_size=96)
        box.append(icon)
        box.append(label("One more thing this app needs", "title-2", xalign=0.5))
        self.message = label("")
        box.append(self.message)
        self.check = Gtk.CheckButton(
            label="_Set it up to work without FUSE (starts a little slower)",
            use_underline=True,
            active=True,
        )
        box.append(self.check)
        self.fix_label = label("", "dim-label")
        self.fix_command = label("", "monospace", selectable=True)
        box.append(self.fix_label)
        box.append(self.fix_command)
        self.append(scrolled(box))

    @property
    def no_fuse(self) -> bool:
        return self.check.get_active() and self.get_parent() is not None

    def set_status(self, status) -> None:
        self.message.set_label(status.message)
        has_fix = bool(status.fix_command)
        self.fix_label.set_label("Or install FUSE yourself by typing this in a terminal:")
        self.fix_label.set_visible(has_fix)
        self.fix_command.set_label(status.fix_command)
        self.fix_command.set_visible(has_fix)


DEB_HEADING = "This package gets full access to your system"
DEB_BODY = (
    "Debian packages install with administrator access. Their files can go anywhere on "
    "this computer and their setup scripts run as the administrator (root). A bad package "
    "can break your system or harm your files.\n\nOnly install packages from sources you "
    "trust, such as the developer's official website."
)


class DebWarningPage(WarningPage):
    """The .deb warning, plus details and (if found) a safer Flathub alternative."""

    __gtype_name__ = "PorchDebWarningPage"

    def __init__(self):
        super().__init__(DEB_HEADING, DEB_BODY, icon_name="security-low-symbolic")
        box = self.check.get_parent()
        self.facts = label("", "dim-label")
        box.insert_child_after(self.facts, self.body)
        self.alternative = Adw.PreferencesGroup(visible=False)
        self.alternative_row = Adw.ActionRow(title_lines=0, subtitle_lines=0)
        self.alternative_row.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic"))
        self.alternative_button = Gtk.Button(
            label="_Use Flathub", use_underline=True, valign=Gtk.Align.CENTER
        )
        self.alternative_button.add_css_class("suggested-action")
        self.alternative_row.add_suffix(self.alternative_button)
        self.alternative.add(self.alternative_row)
        box.insert_child_after(self.alternative, self.facts)

    def set_package(self, pkg) -> None:
        facts = [f"Package: {pkg.package} {pkg.version} ({pkg.architecture})"]
        if pkg.maintainer:
            facts.append(f"Maintainer: {pkg.maintainer}")
        if pkg.scripts:
            facts.append(f"Setup scripts that run as administrator: {', '.join(pkg.scripts)}")
        if pkg.depends:
            count = len(pkg.depends)
            facts.append(f"Also needs {plural(count, 'other package')} from your system")
        self.facts.set_label("\n".join(facts))

    def set_alternative(self, alt) -> None:
        if alt is None:
            self.alternative.set_visible(False)
            return
        self.alternative_row.set_title(GObject.markup_escape_text(f"{alt.name} is also on Flathub"))
        self.alternative_row.set_subtitle(
            "There it runs in a sandbox and updates itself. That's the safer choice."
        )
        self.alternative.set_visible(True)


class PermissionsPage(WizardPage):
    """What the app can access, grouped and colour-coded by risk."""

    __gtype_name__ = "PorchPermissionsPage"
    title = "What it can access"

    def __init__(self):
        super().__init__()
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.append(scrolled(self.box))

    show_keys = False  # "Show advanced details" setting

    def _row(self, p: Permission) -> Adw.ActionRow:
        row = Adw.ActionRow(title=GObject.markup_escape_text(p.text), title_lines=0)
        icon_name, css = RISK_ICONS[p.risk]
        icon = Gtk.Image(icon_name=icon_name)
        icon.add_css_class(css)
        risk_words = RISK_WORDS[p.risk]
        icon.set_tooltip_text(risk_words)
        icon.update_property([Gtk.AccessibleProperty.LABEL], [risk_words])
        row.add_prefix(icon)
        if not p.known or self.show_keys:
            row.set_subtitle(GObject.markup_escape_text(p.key))
        return row

    def set_permissions(self, permissions: list[Permission] | None) -> None:
        clear(self.box)
        heading = label("What this app can access", "title-2")
        self.box.append(heading)
        if permissions is None:
            self.box.append(
                label(
                    (
                        "Porch couldn't find out what this app can access. This usually means "
                        "there's no internet connection right now."
                    ),
                    "dim-label",
                )
            )
            return

        risk = overall_risk(permissions)
        summary = label(summary_line(permissions))
        self.box.append(summary)
        if risk == Risk.HIGH:
            note = label(
                "This app asks for a lot of access. Only install it if you trust its developer.",
                "error",
            )
            self.box.append(note)

        important = [p for p in permissions if p.risk > Risk.LOW]
        everyday = [p for p in permissions if p.risk == Risk.LOW]
        for category, items in grouped(important):
            group = Adw.PreferencesGroup(title=category.label)
            for p in items:
                group.add(self._row(p))
            self.box.append(group)

        if everyday:
            group = Adw.PreferencesGroup()
            expander = Adw.ExpanderRow(
                title="Everyday things",
                subtitle=f"{plural(len(everyday), 'low-risk permission')} most apps need",
            )
            for p in sorted(everyday, key=lambda p: p.text):
                expander.add_row(self._row(p))
            group.add(expander)
            self.box.append(group)
        if not important:
            self.box.append(label("Nothing here needs your attention.", "dim-label"))


class SummaryPage(WizardPage):
    """Size, install location and options. Next becomes "Install"."""

    __gtype_name__ = "PorchSummaryPage"
    title = "Ready to install"
    next_label = "_Install"

    def __init__(self):
        super().__init__()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.heading = label("Ready to install", "title-2")
        box.append(self.heading)
        group = Adw.PreferencesGroup()
        self.download_row = Adw.ActionRow(title="Download size")
        self.disk_row = Adw.ActionRow(title="Space needed on disk")
        self.runtime_row = Adw.ActionRow(title="Shared parts (runtimes)", subtitle_lines=0)
        self.location_row = Adw.ActionRow(title="Installed for", subtitle_lines=0)
        for row in (self.download_row, self.disk_row, self.runtime_row, self.location_row):
            # Plain text: "libc6 (>= 2.34)" or a folder with "&" isn't Pango markup.
            row.set_use_markup(False)
            row.set_subtitle_selectable(True)
            group.add(row)
        box.append(group)

        options = Adw.PreferencesGroup(title="Options")
        self.desktop_check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        desktop_row = Adw.ActionRow(
            title="Add a shortcut to the desktop", activatable_widget=self.desktop_check
        )
        desktop_row.add_prefix(self.desktop_check)
        options.add(desktop_row)
        self.desktop_row = options
        box.append(options)
        self.append(scrolled(box))

    @property
    def add_to_desktop(self) -> bool:
        return self.desktop_check.get_active()

    def set_sizes(
        self, download: int | None, installed: int | None, runtimes: list[str] | None = None
    ) -> None:
        self.download_row.set_subtitle(
            format_size(download) if download is not None else "Checking…"
        )
        self.disk_row.set_subtitle(format_size(installed) if installed is not None else "Checking…")
        if runtimes is None:
            self.runtime_row.set_subtitle("Checking…")
        elif runtimes:
            self.runtime_row.set_subtitle(
                f"This app also needs: {', '.join(runtimes)}. Other apps can share these, "
                "so they're only downloaded once."
            )
        else:
            self.runtime_row.set_subtitle("Nothing extra needed")

    def set_location(self, text: str) -> None:
        self.location_row.set_subtitle(text)


class InstallingPage(WizardPage):
    """Progress bar and status text. Can't go back; Next appears when done."""

    __gtype_name__ = "PorchInstallingPage"
    title = "Installing"
    can_go_back = False
    next_label = "_Next"

    def __init__(self):
        super().__init__()
        self.set_property("ready", False)
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, vexpand=True
        )
        self.heading = label("Installing…", "title-2", xalign=0.5)
        self.progress = Gtk.ProgressBar(show_text=True)
        self.progress.update_property([Gtk.AccessibleProperty.LABEL], ["Installation progress"])
        self.status = label("Getting ready…", xalign=0.5)
        self.detail = label("", "dim-label", "caption", xalign=0.5)
        for widget in (self.heading, self.progress, self.status, self.detail):
            box.append(widget)
        self.append(scrolled(box))

    def set_progress(self, fraction: float, status: str, detail: str = "") -> None:
        self.progress.set_fraction(fraction)
        self.progress.set_text(f"{fraction * 100:.0f}%")
        self.status.set_label(status)
        self.detail.set_label(detail)


class FinishedPage(WizardPage):
    """Done! Offer to launch the app."""

    __gtype_name__ = "PorchFinishedPage"
    title = "Finished"
    next_label = "_Finish"
    can_go_back = False
    can_cancel = False

    def __init__(self):
        super().__init__()
        self.status_page = Adw.StatusPage(icon_name="emblem-ok-symbolic", vexpand=True)
        self.launch_button = Gtk.Button(
            label="_Launch now", use_underline=True, halign=Gtk.Align.CENTER
        )
        self.launch_button.add_css_class("pill")
        self.warnings_label = label("", "warning", xalign=0.5)
        self.warnings_label.set_visible(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.append(self.warnings_label)
        box.append(self.launch_button)
        self.status_page.set_child(box)
        self.append(self.status_page)

    def set_warnings(self, warnings: list[str]) -> None:
        """Things that went less than perfectly (an optional part failed, no shortcut…)."""
        self.warnings_label.set_label("\n".join(warnings))
        self.warnings_label.set_visible(bool(warnings))

    def set_app_name(self, name: str, updated: bool = False) -> None:
        self.status_page.set_title(f"{name} is {'up to date' if updated else 'ready'}")
        self.status_page.set_description(
            "You'll find it in your app menu, just like your other apps."
        )
