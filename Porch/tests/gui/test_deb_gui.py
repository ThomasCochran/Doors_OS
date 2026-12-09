# SPDX-License-Identifier: GPL-3.0-or-later
from tests.gui.conftest import pump, wait_for

from deb_builder import build_deb
from porch.core.deb import Alternative, read_deb
from porch.core.inspect import inspect_ref
from porch.gui.window import InstallWindow

MINT = {"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}


class FakeDebs:
    def __init__(self):
        self.installed_pkgs = []

    def installed(self, package):
        return None

    def install(self, pkg, progress=None, cancellable=None):
        progress(0.5, "Installing")
        self.installed_pkgs.append(pkg.package)


def report(tmp_path, monkeypatch, arch="amd64"):
    monkeypatch.setattr("porch.core.deb.os_release", lambda path="": MINT)
    monkeypatch.setattr("porch.core.deb.dpkg_architecture", lambda: "amd64")
    path = tmp_path / "tool.deb"
    path.write_bytes(build_deb(arch=arch))
    return inspect_ref(read_deb(path))


def test_deb_flow(tmp_path, monkeypatch):
    debs = FakeDebs()
    win = InstallWindow(
        None,
        report=report(tmp_path, monkeypatch),
        deb_installer=debs,
        alternative_finder=lambda pkg: Alternative("org.example.Tool", "Tool"),
    )
    win.present()
    pump()
    assert win.deb_warning in win.wizard.pages
    assert win.permissions not in win.wizard.pages
    assert wait_for(lambda: win.deb_warning.alternative.get_visible())
    assert "postinst" in win.deb_warning.facts.get_label()
    win.wizard.next()
    win.wizard.next()
    assert win.wizard.current is win.deb_warning  # must acknowledge
    win.deb_warning.check.set_active(True)
    win.wizard.next()
    assert win.wizard.current is win.summary
    assert "administrator" in win.summary.location_row.get_subtitle()
    # "libc6 (>= 2.34)" must be shown as it is, not parsed as (broken) markup
    assert not win.summary.runtime_row.get_use_markup()
    assert "libc6 (>= 2.34)" in win.summary.runtime_row.get_subtitle()
    win.wizard.next()
    assert wait_for(lambda: win.wizard.current is win.finished)
    assert debs.installed_pkgs == ["example-tool"]
    assert not win.finished.launch_button.get_visible()
    win.close()


def test_wrong_architecture_is_refused(tmp_path, monkeypatch):
    win = InstallWindow(
        None,
        report=report(tmp_path, monkeypatch, arch="arm64"),
        deb_installer=FakeDebs(),
        alternative_finder=lambda pkg: None,
    )
    assert win.root_stack.get_visible_child_name() == "error"
    assert "arm64" in win.error_view.message.get_label()
    win.close()


def test_installed_deb_has_no_open_button(tmp_path, monkeypatch):
    """Porch can't start a .deb's program, so it mustn't offer a button that only fails."""
    from porch.core.preflight import ExistingInstall, InstallStatus
    from porch.gui.status_views import AlreadyInstalledView

    view = AlreadyInstalledView(lambda: None, lambda: None)
    view.show(report(tmp_path, monkeypatch), ExistingInstall(InstallStatus.UP_TO_DATE, "1.2.3"))
    assert not view.open_button.get_visible()


def test_warnings_are_shown_when_finished(tmp_path, monkeypatch):
    """Problems that didn't stop the install used to be collected and never shown."""
    win = InstallWindow(
        None,
        report=report(tmp_path, monkeypatch),
        deb_installer=FakeDebs(),
        alternative_finder=lambda pkg: None,
    )
    assert not win.finished.warnings_label.get_visible()
    win.warnings = ["An optional part couldn't be installed"]
    win._install_done(None)
    assert win.finished.warnings_label.get_visible()
    assert "optional part" in win.finished.warnings_label.get_label()
    win.close()


def test_opening_a_deb_file_needs_no_online_check(tmp_path, monkeypatch):
    """Double-clicking a .deb (e.g. Valve's steam.deb) must not ask "is ''
    reachable?": urllib used to raise ValueError("unknown url type: ''")."""
    deb_report = report(tmp_path, monkeypatch)
    checked = []
    win = InstallWindow(
        None,
        path=deb_report.ref.path,
        inspector=lambda p: deb_report,
        deb_installer=FakeDebs(),
        alternative_finder=lambda pkg: None,
        online_check=lambda url: checked.append(url) or True,
    )
    win.present()
    assert wait_for(lambda: win.root_stack.get_visible_child_name() == "wizard")
    assert checked == []
    win.close()
