#!/usr/bin/env python3
"""Startup time and memory check (roadmap v0.14.0).

Measures, in fresh processes:
  * `porch --version` (CLI start)
  * importing the GUI and building the install wizard for a real app (needs a display;
    the smoke test uses GTK's headless Broadway backend)
Prints a small table; exits 1 if a budget is exceeded.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUDGET = {"cli_start_s": 1.0, "gui_ready_s": 3.0, "gui_rss_mb": 250}

GUI_PROBE = r"""
import json, resource, sys, time
t0 = time.perf_counter()
sys.path[:0] = [sys.argv[1] + "/src", sys.argv[1] + "/tests"]
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, GLib
Adw.init()
from conftest import FIXTURES, FakeFlathub, FakePeek
from porch.core.appstream import FlathubClient
from porch.core.flatpakref import load_flatpakref
from porch.core.inspect import inspect_ref
from porch.gui.window import InstallWindow
ref = load_flatpakref(FIXTURES / "flatpakref" / "org.mozilla.firefox.flatpakref")
report = inspect_ref(ref, flathub=FlathubClient(fetch=FakeFlathub()), peek=FakePeek())
win = InstallWindow(None, report=report, estimator=lambda r, i: None, check_existing=False)
win.present()
ctx = GLib.MainContext.default()
while ctx.pending():
    ctx.iteration(False)
ready = time.perf_counter() - t0
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
print(json.dumps({"gui_ready_s": round(ready, 3), "gui_rss_mb": round(rss, 1)}))
"""


def main() -> int:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    results = {}
    runs = []
    for _ in range(3):
        start = time.perf_counter()
        subprocess.run(
            [sys.executable, "-m", "porch", "--version"], env=env, check=True, capture_output=True
        )
        runs.append(time.perf_counter() - start)
    results["cli_start_s"] = round(min(runs), 3)
    if (
        os.environ.get("GDK_BACKEND")
        or os.environ.get("WAYLAND_DISPLAY")
        or os.environ.get("DISPLAY")
    ):
        out = subprocess.run(
            [sys.executable, "-c", GUI_PROBE, str(ROOT)],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        results.update(json.loads(out.strip().splitlines()[-1]))
    failed = False
    for key, value in results.items():
        ok = value <= BUDGET[key]
        failed |= not ok
        print(f"{key:<14} {value:>8}   (budget {BUDGET[key]})  {'ok' if ok else 'OVER BUDGET'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
