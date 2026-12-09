# SPDX-License-Identifier: GPL-3.0-or-later
"""Live tests against the real Flathub. Opt-in: PORCH_LIVE_TESTS=1.

They only read from the network. The Flatpak "peek" installation they use
lives in pytest's temporary folder, never in the real system installation.
"""

import os

import pytest

from conftest import FIXTURES
from porch.core.inspect import inspect_file

pytestmark = [
    pytest.mark.network,
    pytest.mark.flatpak,
    pytest.mark.skipif(os.environ.get("PORCH_LIVE_TESTS") != "1", reason="set PORCH_LIVE_TESTS=1"),
]


def test_inspect_real_calculator():
    report = inspect_file(FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref")
    assert report.warnings == []
    assert report.display_name == "Calculator"
    assert report.metadata.runtime.startswith("org.gnome.Platform/")
    assert report.ref_info.download_size > 0
