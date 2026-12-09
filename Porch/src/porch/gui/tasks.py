# SPDX-License-Identifier: GPL-3.0-or-later
"""Run slow work off the main thread so the window never freezes."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from gi.repository import GLib


def run_in_thread(
    work: Callable[[], Any],
    on_done: Callable[[Any], None],
    on_error: Callable[[BaseException], None],
) -> threading.Thread:
    """Call ``work()`` in a thread; deliver the result or error on the main thread."""

    def target():
        try:
            result = work()
        except BaseException as exc:  # noqa: BLE001 - handed to on_error
            GLib.idle_add(_once, on_error, exc)
        else:
            GLib.idle_add(_once, on_done, result)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread


def _once(callback, value):
    callback(value)
    return GLib.SOURCE_REMOVE


def on_main(callback: Callable[..., Any], *args) -> None:
    """Schedule ``callback(*args)`` on the main thread (fire and forget)."""
    GLib.idle_add(_once, lambda _v: callback(*args), None)


def ask_from_thread(ask: Callable[[Callable[[bool], None]], None]) -> bool:
    """From a worker thread, show a question on the main thread and wait for the answer.

    ``ask(reply)`` runs on the main thread and must eventually call ``reply(bool)``.
    """
    answered = threading.Event()
    answer = {"value": False}

    def reply(value: bool) -> None:
        answer["value"] = bool(value)
        answered.set()

    on_main(ask, reply)
    answered.wait()
    return answer["value"]
