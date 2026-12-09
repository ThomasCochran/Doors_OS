# SPDX-License-Identifier: GPL-3.0-or-later
"""Small widget helpers shared by every Porch window."""

from __future__ import annotations

from gi.repository import Adw, Gtk, Pango

from porch.core.installed import InstalledApp


def label(
    text: str = "", *classes: str, wrap: bool = True, xalign: float = 0.0, selectable: bool = False
) -> Gtk.Label:
    """A wrapping label with the given CSS style classes (``"title-2"``, ``"dim-label"``…)."""
    widget = Gtk.Label(label=text, wrap=wrap, xalign=xalign, selectable=selectable)
    widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    for css in classes:
        widget.add_css_class(css)
    return widget


def scrolled(child: Gtk.Widget, max_width: int = 560) -> Gtk.ScrolledWindow:
    """Centre ``child`` in a clamp and make it scroll on small screens."""
    clamp = Adw.Clamp(maximum_size=max_width, tightening_threshold=max_width - 120)
    clamp.set_child(child)
    clamp.set_margin_top(18)
    clamp.set_margin_bottom(18)
    clamp.set_margin_start(12)
    clamp.set_margin_end(12)
    window = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    window.set_child(clamp)
    return window


def clear(box: Gtk.Box) -> None:
    """Remove every child of ``box``."""
    while (child := box.get_first_child()) is not None:
        box.remove(child)


def app_icon(app: InstalledApp, size: int = 48) -> Gtk.Image:
    """The installed app's own icon, or a generic one."""
    image = Gtk.Image(pixel_size=size)
    if app.icon_path:
        image.set_from_file(app.icon_path)
    else:
        image.set_from_icon_name("application-x-executable")
    return image
