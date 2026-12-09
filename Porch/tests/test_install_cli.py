# SPDX-License-Identifier: GPL-3.0-or-later
import io

import pytest

from conftest import FIXTURES
from porch import cli, cli_output
from porch.core.errors import CancelledError
from porch.core.installer import (
    InstallPlan,
    InstallState,
    PlannedOp,
    ProgressInfo,
    RemoteRequest,
)

CALC = FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref"

PLAN = InstallPlan(
    ops=[
        PlannedOp(
            "install", "runtime/org.gnome.Platform/x86_64/49", "flathub", 400_000_000, 1_100_000_000
        ),
        PlannedOp(
            "install", "app/org.gnome.Calculator/x86_64/stable", "flathub", 2_000_000, 5_000_000
        ),
    ]
)


def test_plan_totals():
    assert PLAN.download_size == 402_000_000
    assert PLAN.installed_size == 1_105_000_000
    assert [op.name for op in PLAN.runtimes] == ["org.gnome.Platform"]
    assert [op.name for op in PLAN.apps] == ["org.gnome.Calculator"]


def test_render_plan():
    text = cli_output.render_plan(PLAN)
    assert "org.gnome.Platform (runtime)" in text
    assert "1 shared part" in text
    assert "402.0 MB to download, 1.1 GB on disk" in text


def test_progress_printer():
    out = io.StringIO()
    printer = cli_output.ProgressPrinter(out)
    printer(ProgressInfo(0.5, "Installing X (1 of 2)"))
    printer(ProgressInfo(0.5, "Installing X (1 of 2)"))  # duplicate: not re-printed
    printer.finish()
    assert out.getvalue().count("50%") == 1
    assert out.getvalue().endswith("\n")


def test_ask_without_terminal(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert cli_output.ask("Add?", default=False) is False
    assert cli_output.ask("Go?", default=True) is True
    assert cli_output.ask("Anything?", default=False, assume_yes=True) is True


class FakeInstaller:
    label = "just for you"

    def __init__(self, state=None, fail=None):
        self._state = state or InstallState(installed=False)
        self.fail = fail
        self.calls = []

    def state(self, ref):
        return self._state

    def _do(self, name, target, callbacks, cancellable=None, **kw):
        self.calls.append(name)
        if self.fail:
            raise self.fail
        if callbacks.confirm_remote:
            callbacks.confirm_remote(
                RemoteRequest("flathub", "https://dl.flathub.org/repo/", False)
            )
        if callbacks.confirm_plan and not callbacks.confirm_plan(PLAN):
            raise CancelledError("You chose not to continue.")
        callbacks.progress(ProgressInfo(1.0, "Installing"))
        return PLAN

    def install(self, source, callbacks, cancellable=None, reinstall=False):
        return self._do("install", source, callbacks, cancellable)

    def update(self, ref, callbacks, cancellable=None):
        return self._do("update", ref, callbacks, cancellable)

    def remove(self, name, callbacks, cancellable=None, branch=None):
        return self._do("remove", name, callbacks, cancellable)


@pytest.fixture(autouse=True)
def assume_online(monkeypatch):
    monkeypatch.setattr(cli, "is_online", lambda url: True)


@pytest.fixture
def fake(monkeypatch):
    holder = {"inst": FakeInstaller()}
    monkeypatch.setattr(cli, "make_installer", lambda args: holder["inst"])
    monkeypatch.setattr(cli, "_cancellable_and_sigint", lambda: (None, lambda: None))
    return holder


def test_install_yes(fake, capsys):
    assert cli.main(["install", "-y", str(CALC)]) == 0
    out = capsys.readouterr().out
    assert "Add this source? yes" in out
    assert "is installed" in out
    assert fake["inst"].calls == ["install"]


def test_install_dry_run(fake, capsys):
    assert cli.main(["install", "--dry-run", "-y", str(CALC)]) == 0
    assert "Dry run" in capsys.readouterr().out


def test_already_installed(fake, capsys):
    fake["inst"] = FakeInstaller(InstallState(True, version="49.0", update_available=False))
    assert cli.main(["install", "-y", str(CALC)]) == 0
    assert "already installed (version 49.0)" in capsys.readouterr().out
    assert fake["inst"].calls == []


def test_update_available(fake, capsys):
    fake["inst"] = FakeInstaller(InstallState(True, update_available=True))
    assert cli.main(["install", "-y", str(CALC)]) == 0
    assert "update is available" in capsys.readouterr().out
    assert fake["inst"].calls == ["update"]


def test_install_error_is_plain(fake, capsys):
    from porch.core.errors import explain_error

    fake["inst"] = FakeInstaller(fail=explain_error("flatpak-error-quark", 18, "ENOSPC"))
    assert cli.main(["install", "-y", str(CALC)]) == 1
    assert "enough free disk space" in capsys.readouterr().err


def test_remove(fake, capsys):
    assert cli.main(["remove", "-y", "org.gnome.Calculator"]) == 0
    assert "was removed" in capsys.readouterr().out


def test_offline_install_is_explained(fake, monkeypatch, capsys):
    monkeypatch.setattr(cli, "is_online", lambda url: False)
    assert cli.main(["install", "-y", str(CALC)]) == 1
    assert "not connected to the internet" in capsys.readouterr().err


def test_older_bundle_is_not_installed_over_newer(fake, monkeypatch, capsys):
    bundle = FIXTURES / "bundle" / "adwaita-dark-signed.flatpak"
    fake["inst"] = FakeInstaller(InstallState(True, version="99.0"))
    from porch.core.inspect import AppReport

    real = cli.inspect_bundle

    def with_version(ref):
        report: AppReport = real(ref)
        report.details.version = "1.0"
        return report

    monkeypatch.setattr(cli, "inspect_bundle", with_version)
    assert cli.main(["install", "-y", str(bundle)]) == 0
    assert "won't replace it" in capsys.readouterr().out
    assert fake["inst"].calls == []
