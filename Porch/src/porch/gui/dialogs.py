# SPDX-License-Identifier: GPL-3.0-or-later
"""Small yes/no dialogs (Adw.AlertDialog on libadwaita ≥ 1.5, MessageDialog before)."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gtk


def confirm(
    parent: Gtk.Widget,
    heading: str,
    body: str,
    yes_label: str,
    on_answer: Callable[[bool], None],
    *,
    no_label: str = "_Cancel",
    destructive: bool = False,
) -> Gtk.Widget:
    appearance = (
        Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED
    )

    def responded(_dialog, response: str) -> None:
        on_answer(response == "yes")

    if hasattr(Adw, "AlertDialog"):
        dialog = Adw.AlertDialog(heading=heading, body=body)
    else:  # libadwaita 1.4
        dialog = Adw.MessageDialog(transient_for=parent.get_root(), heading=heading, body=body)
    dialog.add_response("no", no_label)
    dialog.add_response("yes", yes_label)
    dialog.set_response_appearance("yes", appearance)
    dialog.set_default_response("no" if destructive else "yes")
    dialog.set_close_response("no")
    dialog.connect("response", responded)
    if hasattr(Adw, "AlertDialog"):
        dialog.present(parent)
    else:
        dialog.present()
    return dialog
