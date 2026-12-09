# SPDX-License-Identifier: GPL-3.0-or-later
"""The test fakes must only offer what the real classes offer.

Porch 1.0 shipped with ``porch cleanup`` calling ``FlatpakInstaller.remove_refs``,
which only existed on a fake, so every test passed while the real command crashed.
"""

import inspect

import pytest
from tests.gui import test_installed_view, test_polish, test_wizard

import test_install_cli
from porch.core.installer import FlatpakInstaller

FAKES = [
    test_install_cli.FakeInstaller,
    test_installed_view.FakeInstaller,
    test_polish.FakeInstaller,
    test_wizard.FakeInstaller,
]


def public_names(cls) -> set[str]:
    return {name for name in vars(cls) if not name.startswith("_")}


@pytest.mark.parametrize("fake", FAKES, ids=lambda f: f.__module__)
def test_fake_installer_matches_flatpak_installer(fake):
    real = set(dir(FlatpakInstaller)) | {"path", "scope"}  # set in __init__
    assert public_names(fake) - real == set()
    for name in public_names(fake):
        member = getattr(fake, name)
        if inspect.isfunction(member):
            real_params = inspect.signature(getattr(FlatpakInstaller, name)).parameters
            for param in inspect.signature(member).parameters:
                if param not in ("self", "kw", "kwargs"):
                    assert param in real_params, f"{fake.__name__}.{name}({param}=…)"
