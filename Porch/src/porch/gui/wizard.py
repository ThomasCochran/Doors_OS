# SPDX-License-Identifier: GPL-3.0-or-later
"""A generic Back / Next / Cancel wizard for libadwaita."""

from __future__ import annotations

from gi.repository import Adw, Gio, GObject, Gtk


class WizardPage(Gtk.Box):
    """One step of the wizard.

    Subclasses set ``title`` and ``next_label`` and flip the ``ready``
    property when the person may continue. ``can_go_back`` controls the
    Back button; ``can_cancel`` the Cancel button.
    """

    __gtype_name__ = "PorchWizardPage"

    ready = GObject.Property(type=bool, default=True)
    title = "Step"
    next_label = "_Next"
    can_go_back = True
    can_cancel = True

    def __init__(self, **kwargs):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, **kwargs)

    def on_shown(self) -> None:
        """Called every time the page becomes visible."""


class Wizard(Adw.Bin):
    """Shows one :class:`WizardPage` at a time with a button bar underneath.

    Signals: ``cancel-requested`` (the person pressed Cancel or Escape) and
    ``finished`` (Next on the last page).
    """

    __gtype_name__ = "PorchWizard"
    __gsignals__ = {
        "cancel-requested": (GObject.SignalFlags.RUN_LAST, None, ()),
        "finished": (GObject.SignalFlags.RUN_LAST, None, ()),
        "page-changed": (GObject.SignalFlags.RUN_LAST, None, (int,)),
    }

    def __init__(self, pages: list[WizardPage] | None = None):
        super().__init__()
        self.pages: list[WizardPage] = []
        self.index = -1
        self._ready_handler = None

        self.actions = Gio.SimpleActionGroup()
        for name, callback in (("next", self.next), ("back", self.back), ("cancel", self.cancel)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, cb=callback: cb())
            self.actions.add_action(action)
        self.insert_action_group("wizard", self.actions)

        self.stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, vexpand=True
        )

        self.cancel_button = Gtk.Button(
            label="_Cancel", use_underline=True, action_name="wizard.cancel"
        )
        self.back_button = Gtk.Button(label="_Back", use_underline=True, action_name="wizard.back")
        self.next_button = Gtk.Button(label="_Next", use_underline=True, action_name="wizard.next")
        self.next_button.add_css_class("suggested-action")
        self.step_label = Gtk.Label(hexpand=True, xalign=0.5)
        self.step_label.add_css_class("dim-label")
        self.step_label.add_css_class("caption")

        bar = Gtk.Box(spacing=6, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        bar.append(self.cancel_button)
        bar.append(self.step_label)
        bar.append(self.back_button)
        bar.append(self.next_button)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.stack)
        box.append(Gtk.Separator())
        box.append(bar)
        self.set_child(box)

        # Keyboard: Escape = Cancel, Enter = Next (focused buttons still get Enter first).
        shortcuts = Gtk.ShortcutController(scope=Gtk.ShortcutScope.MANAGED)
        shortcuts.set_propagation_phase(Gtk.PropagationPhase.BUBBLE)
        for trigger, action in (
            ("Escape", "wizard.cancel"),
            ("Return", "wizard.next"),
            ("KP_Enter", "wizard.next"),
        ):
            shortcuts.add_shortcut(
                Gtk.Shortcut(
                    trigger=Gtk.ShortcutTrigger.parse_string(trigger),
                    action=Gtk.ShortcutAction.parse_string(f"action({action})"),
                )
            )
        self.add_controller(shortcuts)

        for page in pages or []:
            self.add_page(page)
        if self.pages:
            self.go_to(0)

    # --- pages ------------------------------------------------------------

    def set_pages(self, pages: list[WizardPage]) -> None:
        """Replace the page list (pages can be added or removed per app file)."""
        if self.current is not None and self._ready_handler is not None:
            self.current.disconnect(self._ready_handler)
            self._ready_handler = None
        for page in self.pages:
            if page.get_parent() is self.stack:
                self.stack.remove(page)
        self.pages = []
        self.index = -1
        for page in pages:
            self.add_page(page)
        if self.pages:
            self.go_to(0)

    def add_page(self, page: WizardPage) -> None:
        self.pages.append(page)
        self.stack.add_named(page, f"page{len(self.pages) - 1}")

    @property
    def current(self) -> WizardPage | None:
        return self.pages[self.index] if 0 <= self.index < len(self.pages) else None

    def go_to(self, index: int) -> None:
        if not 0 <= index < len(self.pages):
            return
        if self.current is not None and self._ready_handler is not None:
            self.current.disconnect(self._ready_handler)
        forward = index >= self.index
        self.index = index
        page = self.pages[index]
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_LEFT if forward else Gtk.StackTransitionType.SLIDE_RIGHT
        )
        self.stack.set_visible_child(page)
        self._ready_handler = page.connect("notify::ready", lambda *_args: self.update_buttons())
        self.update_buttons()
        page.on_shown()
        self.emit("page-changed", index)

    def go_to_page(self, page: WizardPage) -> None:
        self.go_to(self.pages.index(page))

    def update_buttons(self) -> None:
        page = self.current
        if page is None:
            return
        self.next_button.set_label(page.next_label)
        self.actions.lookup_action("next").set_enabled(page.ready)
        self.actions.lookup_action("back").set_enabled(page.can_go_back and self.index > 0)
        self.actions.lookup_action("cancel").set_enabled(page.can_cancel)
        self.back_button.set_visible(page.can_go_back and self.index > 0)
        self.cancel_button.set_visible(page.can_cancel)
        self.step_label.set_label(f"Step {self.index + 1} of {len(self.pages)} · {page.title}")
        if page.ready and self.get_root() is not None:
            self.get_root().set_default_widget(self.next_button)

    # --- navigation -------------------------------------------------------

    def next(self) -> None:
        page = self.current
        if page is None or not page.ready:
            return
        if self.index == len(self.pages) - 1:
            self.emit("finished")
        else:
            self.go_to(self.index + 1)

    def back(self) -> None:
        page = self.current
        if page is not None and page.can_go_back and self.index > 0:
            self.go_to(self.index - 1)

    def cancel(self) -> None:
        page = self.current
        if page is None or page.can_cancel:
            self.emit("cancel-requested")
