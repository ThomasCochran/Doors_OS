# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from deb_builder import build_deb
from porch import cli
from porch.core.deb import (
    Alternative,
    check_compatibility,
    find_flathub_alternative,
    is_debian_family,
    parse_control,
    read_deb,
)
from porch.core.detect import DEB, detect, load_source
from porch.core.errors import BadFileError, CancelledError, PorchError
from porch.core.inspect import inspect_ref
from porch.core.packagekit import (
    EXIT_CANCELLED,
    EXIT_FAILED,
    EXIT_SUCCESS,
    DebInstaller,
    PackageKitClient,
    Transport,
)
from porch.core.registry import Registry

MINT = {"ID": "linuxmint", "ID_LIKE": "ubuntu debian", "PRETTY_NAME": "Linux Mint 22"}
CACHY = {"ID": "cachyos", "ID_LIKE": "arch", "PRETTY_NAME": "CachyOS"}


@pytest.fixture
def deb(tmp_path):
    def make(name="example-tool_1.2.3_amd64.deb", **kwargs):
        path = tmp_path / name
        path.write_bytes(build_deb(**kwargs))
        return path

    return make


@pytest.mark.parametrize("compression", ["gz", "xz", "zst"])
def test_read_deb(deb, compression):
    pkg = read_deb(deb(compression=compression))
    assert (pkg.package, pkg.version, pkg.architecture) == ("example-tool", "1.2.3", "amd64")
    assert pkg.summary == "A handy example tool"
    assert pkg.description == "This package exists for Porch's tests.\n\nIt has two paragraphs."
    assert pkg.installed_size == 2048 * 1024
    assert pkg.depends == ["libc6 (>= 2.34)", "libgtk-3-0"]
    assert pkg.scripts == ["postinst"]


def test_zstd_deb_on_python_without_zstd(deb, monkeypatch):
    """Ubuntu's own packages are zstd-compressed, and Python before 3.14 can't read that."""
    import shutil
    import sys

    path = deb(compression="zst")
    monkeypatch.setitem(sys.modules, "compression", None)
    monkeypatch.setitem(sys.modules, "compression.zstd", None)
    monkeypatch.setitem(sys.modules, "zstandard", None)
    if shutil.which("zstd"):
        assert read_deb(path).package == "example-tool"  # falls back to the zstd program
    monkeypatch.setattr("porch.core.deb.shutil.which", lambda name: None)
    with pytest.raises(BadFileError, match="zstd") as err:
        read_deb(path)
    assert "damaged" not in err.value.message


def test_read_deb_skips_the_packaged_files(deb, tmp_path):
    """Only the control archive is read: a broken or huge data.tar doesn't matter."""
    data = deb().read_bytes()
    cut = tmp_path / "cut.deb"
    cut.write_bytes(data[: data.index(b"data.tar.xz") + 60])
    assert read_deb(cut).package == "example-tool"


def test_parse_control_continuations():
    fields = parse_control("Package: x\nDescription: short\n long one\n .\n more\n")
    assert fields["Description"] == "short\nlong one\n.\nmore"


@pytest.mark.parametrize("data", [b"", b"!<arch>\n", b"not a deb", b"!<arch>\nxxxxxxxxx"])
def test_broken_debs(tmp_path, data):
    path = tmp_path / "bad.deb"
    path.write_bytes(data)
    with pytest.raises(BadFileError):
        read_deb(path)


def test_family_detection(monkeypatch):
    monkeypatch.delenv("PORCH_FORCE_DEB", raising=False)
    assert is_debian_family(MINT)
    assert is_debian_family({"ID": "zorin", "ID_LIKE": "ubuntu"})
    assert not is_debian_family(CACHY)
    assert not is_debian_family({"ID": "fedora"})


def test_hidden_on_non_debian_systems(deb, monkeypatch):
    monkeypatch.delenv("PORCH_FORCE_DEB", raising=False)
    monkeypatch.setattr("porch.core.deb.os_release", lambda path="": CACHY)
    path = deb()
    assert detect(path) == DEB
    with pytest.raises(BadFileError) as info:
        load_source(path)
    assert "CachyOS" in info.value.message and "Flathub" in info.value.message


def test_compatibility():
    pkg = type("P", (), {"architecture": "arm64"})()
    assert not check_compatibility(pkg, arch="amd64", release=MINT).ok
    pkg.architecture = "all"
    assert check_compatibility(pkg, arch="amd64", release=MINT).ok
    pkg.architecture = "amd64"
    result = check_compatibility(pkg, arch="amd64", release=CACHY)
    assert not result.ok and "CachyOS" in result.problems[0]


def test_flathub_alternative(deb):
    pkg = read_deb(deb(package="vlc"))
    hits = [
        {"app_id": "com.stremio.Service", "name": "Stremio"},
        {"app_id": "org.videolan.VLC", "name": "VLC", "summary": "Media player"},
    ]
    alt = find_flathub_alternative(pkg, search=lambda q: hits)
    assert alt == Alternative("org.videolan.VLC", "VLC", "Media player")
    assert alt.flatpakref_url.endswith("/org.videolan.VLC.flatpakref")
    assert find_flathub_alternative(pkg, search=lambda q: hits[:1]) is None

    def offline(q):
        raise PorchError("offline")

    assert find_flathub_alternative(pkg, search=offline) is None


def test_inspect_deb(deb, monkeypatch):
    monkeypatch.setenv("PORCH_FORCE_DEB", "1")
    report = inspect_ref(load_source(deb()))
    assert report.is_deb
    assert report.details.developer == "Example Devs"
    assert report.permissions is None


# --- PackageKit ---------------------------------------------------------------------


class FakeTransport(Transport):
    script: list = []

    def __init__(self, log, exit_code=EXIT_SUCCESS, error=None, packages=()):
        self.log, self.exit_code, self.error, self.packages = log, exit_code, error, packages

    def run(self, method, signature, args, on_signal, on_percentage, cancellable=None):
        self.log.append((method, args))
        on_percentage(40, 8)
        for package in self.packages:
            on_signal("Package", package)
        if self.error:
            on_signal("ErrorCode", self.error)
        on_signal("Finished", (self.exit_code, 100))


def client(log, **kwargs):
    return PackageKitClient(lambda: FakeTransport(log, **kwargs))


def test_packagekit_install_and_progress():
    log, steps = [], []
    client(log).install_file("/tmp/x.deb", progress=lambda f, t: steps.append((f, t)))
    assert log == [("InstallFiles", (0, ["/tmp/x.deb"]))]
    assert steps == [(0.4, "Downloading")]


def test_packagekit_errors_are_plain():
    with pytest.raises(PorchError) as info:
        client([], exit_code=EXIT_FAILED, error=(9, "Unmet dependencies: libfoo")).install_file(
            "/x.deb"
        )
    assert "needs other software" in info.value.message
    with pytest.raises(CancelledError):
        client([], exit_code=EXIT_CANCELLED).install_file("/x.deb")


def test_packagekit_remove_resolves_first():
    log = []
    pk = client(log, packages=[(1, "example-tool;1.2.3;amd64;installed", "x")])
    pk.remove_package("example-tool")
    assert [m for m, _ in log] == ["Resolve", "RemovePackages"]
    assert log[1][1][1] == ["example-tool;1.2.3;amd64;installed"]
    with pytest.raises(PorchError, match="isn't installed"):
        client([]).remove_package("example-tool")


def test_deb_installer_registry(deb, isolated_xdg):
    log = []
    installer = DebInstaller(client(log, packages=[(1, "example-tool;1.2.3;amd64;i", "")]))
    pkg = read_deb(deb())
    installer.install(pkg)
    assert Registry().get("example-tool").kind == "deb"
    installer.uninstall("example-tool")
    assert Registry().get("example-tool") is None


def test_cli_install_deb(deb, monkeypatch, capsys, isolated_xdg):
    monkeypatch.setenv("PORCH_FORCE_DEB", "1")
    monkeypatch.setattr("porch.core.deb.dpkg_architecture", lambda: "amd64")
    monkeypatch.setattr("porch.core.deb.os_release", lambda path="": MINT)
    monkeypatch.setattr(
        "porch.core.deb.find_flathub_alternative",
        lambda pkg: Alternative("org.example.Tool", "Example Tool"),
    )
    log = []
    monkeypatch.setattr(
        "porch.core.packagekit.PackageKitClient.__init__",
        lambda self, factory=None: setattr(self, "transport_factory", lambda: FakeTransport(log)),
    )
    assert cli.main(["install", "-y", str(deb())]) == 0
    out = capsys.readouterr().out
    assert "administrator (root) access" in out
    assert "also on Flathub" in out
    assert "setup scripts as root: postinst" in out
    assert log[0][0] == "InstallFiles"
