# SPDX-License-Identifier: GPL-3.0-or-later
"""meson.build lists Porch's modules by hand: it must name every one.

A module missing from it is silently left out of the installed package.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "porch"


def modules() -> set[str]:
    return {str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")}


def test_meson_installs_every_module():
    listed = set(re.findall(r"'([\w/]+\.py)'", (PACKAGE / "meson.build").read_text()))
    assert listed == modules()
