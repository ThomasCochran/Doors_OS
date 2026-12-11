# SPDX-License-Identifier: GPL-3.0-or-later
"""Setting Windows programs up with Bottles and Lutris (with a fake Bottles)."""

import subprocess
from pathlib import Path

import pytest

from porch import cli
from porch.core.errors import PorchError
from porch.core.installed import list_registry_apps
from porch.core.registry import Registry
from porch.core.windows import WindowsProgram, load_alternatives, suggest
from porch.core.wine import (
    BOTTLES_ID,
    LNK_HEADER,
    LUTRIS_ID,
    BottlesInstaller,
    BottlesNotReadyError,
    LutrisGame,
    installer_type,
    is_installer,
    is_program_shortcut,
    lnk_target,
    lutris_command,
)

START_MENU = "drive_c/ProgramData/Microsoft/Windows/Start Menu/Programs"


def lnk(target: str, utf16: bool = False) -> bytes:
    text = target.encode("utf-16-le") if utf16 else target.encode("latin-1")
    return LNK_HEADER + b"\0" * 68 + text + b"\0\0"


class FakeBottles:
    """Answers ``flatpak run --command=bottles-cli …`` the way Bottles would."""

    def __init__(self, root: Path, shortcuts=None, new_fails: str = ""):
        self.root = root
        self.calls: list[list[str]] = []
        self.shortcuts = shortcuts if shortcuts is not None else {"Notepad++": "notepad++.exe"}
        self.new_fails = new_fails

    def __call__(self, cmd):
        self.calls.append(cmd)
        args = cmd[cmd.index(BOTTLES_ID) + 1 :]
        if args[0] == "new":
            if self.new_fails:
                return subprocess.CompletedProcess(cmd, 1, "", self.new_fails)
            (self.root / args[args.index("--bottle-name") + 1] / "drive_c").mkdir(parents=True)
        elif args[0] == "run":
            menu = self.root / args[args.index("-b") + 1] / START_MENU
            menu.mkdir(parents=True, exist_ok=True)
            for name, exe in self.shortcuts.items():
                (menu / f"{name}.lnk").write_bytes(lnk(f"C:\\Program Files\\App\\{exe}"))
        return subprocess.CompletedProcess(cmd, 0, "", "")


@pytest.fixture
def bottles(tmp_path):
    fake = FakeBottles(tmp_path / "bottles")
    installer = BottlesInstaller(
        registry=Registry(tmp_path / "registry.json"),
        apps_dir=tmp_path / "applications",
        bottles_dir=tmp_path / "bottles",
        run=fake,
        start=lambda cmd: fake.calls.append(["started", *cmd]),
        wait_for_shortcuts=0,
    )
    installer.fake = fake
    return installer


def setup_file(tmp_path, name="npp.8.6.Installer.x64.exe", data=b"MZ" + b"\0" * 100):
    path = tmp_path / "Downloads" / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture(autouse=True)
def has_flatpak(monkeypatch):
    monkeypatch.setattr("porch.core.wine.shutil.which", lambda name: f"/usr/bin/{name}")


def test_installer_or_program():
    assert is_installer(WindowsProgram("x/zoom.msi", "msi"))
    assert is_installer(WindowsProgram("x/FooSetup.exe", "exe"))
    assert is_installer(WindowsProgram("x/tool.exe", "exe", installer_type="Inno Setup"))
    assert not is_installer(WindowsProgram("x/putty.exe", "exe"))
    assert installer_type(b"MZ....Nullsoft.NSIS....") == "Nullsoft.NSIS"
    assert installer_type(b"MZ plain program") == ""


def test_lnk_targets(tmp_path):
    assert lnk_target(lnk("C:\\Program Files\\App\\app.exe")) == "C:\\Program Files\\App\\app.exe"
    assert lnk_target(lnk("C:\\Games\\game.exe", utf16=True)) == "C:\\Games\\game.exe"
    assert lnk_target(b"not a shortcut") == ""
    for name, target, expected in [
        ("App", "C:\\App\\app.exe", True),
        ("Uninstall App", "C:\\App\\uninst.exe", False),
        ("App Website", "C:\\App\\site.url", False),
        ("Read Me", "C:\\App\\readme.txt", False),
        ("Manual", "C:\\App\\manual.pdf", False),
    ]:
        path = tmp_path / f"{name}.lnk"
        path.write_bytes(lnk(target))
        assert is_program_shortcut(path) is expected, name


def test_install_runs_installer_in_a_new_bottle(bottles, tmp_path):
    path = setup_file(tmp_path)
    program = WindowsProgram(str(path), "exe", product_name="Notepad++", version="8.6")
    steps = []
    entry = bottles.install(program, progress=lambda f, t: steps.append(t))

    new, run = bottles.fake.calls
    assert new[:3] == ["flatpak", "run", "--command=bottles-cli"]
    assert new[-5:] == ["new", "--bottle-name", "Notepad", "--environment", "application"]
    assert f"--filesystem={path.parent}:ro" in run
    assert run[-4:] == ["-b", "Notepad", "-e", str(path)]
    assert "Running the Notepad++ installer" in " ".join(steps)

    assert entry.kind == "windows" and entry.app_id == "windows.Notepad"
    assert [launcher["name"] for launcher in entry.extra["launchers"]] == ["Notepad++"]
    desktop = Path(entry.desktop_file).read_text()
    assert "Name=Notepad++" in desktop and "X-Porch-AppId=windows.Notepad" in desktop
    assert "bottles-cli com.usebottles.bottles run -b Notepad -e" in desktop
    apps = list_registry_apps(bottles.registry)
    assert [(a.name, a.kind_label) for a in apps] == [("Notepad++", "Windows program (Bottles)")]


def test_portable_program_is_copied(bottles, tmp_path):
    path = setup_file(tmp_path, "putty.exe")
    entry = bottles.install(WindowsProgram(str(path), "exe", product_name="PuTTY"))
    copied = tmp_path / "bottles" / "PuTTY" / "drive_c" / "Program Files" / "PuTTY" / "putty.exe"
    assert copied.read_bytes() == path.read_bytes()
    assert entry.extra["launchers"][0]["target"] == str(copied)
    assert [c[-5] for c in bottles.fake.calls] == ["new"]  # nothing run


def test_second_copy_gets_its_own_bottle(bottles, tmp_path):
    program = WindowsProgram(str(setup_file(tmp_path)), "exe", product_name="Notepad++")
    first, second = bottles.install(program), bottles.install(program)
    assert (first.path, second.path) == ("Notepad", "Notepad-2")


def test_installer_that_adds_nothing_then_rescan(bottles, tmp_path):
    bottles.fake.shortcuts = {}
    program = WindowsProgram(str(setup_file(tmp_path)), "exe", product_name="Notepad++")
    entry = bottles.install(program)
    assert entry.extra["launchers"] == [] and entry.desktop_file == ""
    with pytest.raises(PorchError):
        bottles.launch(entry.app_id)
    menu = tmp_path / "bottles" / "Notepad" / START_MENU
    menu.mkdir(parents=True, exist_ok=True)
    (menu / "Notepad++.lnk").write_bytes(lnk("C:\\npp\\notepad++.exe"))
    entry = bottles.rescan(entry.app_id)
    assert [launcher["name"] for launcher in entry.extra["launchers"]] == ["Notepad++"]
    assert len(bottles.rescan(entry.app_id).extra["launchers"]) == 1  # not added twice


def test_launch_and_uninstall(bottles, tmp_path):
    program = WindowsProgram(str(setup_file(tmp_path)), "exe", product_name="Notepad++")
    entry = bottles.install(program)
    bottles.launch(entry.app_id)
    assert bottles.fake.calls[-1][0] == "started"
    assert bottles.fake.calls[-1][-4:-1] == ["-b", "Notepad", "-e"]

    bottles.uninstall(entry.app_id)
    assert not (tmp_path / "bottles" / "Notepad").exists()
    assert not Path(entry.desktop_file).exists()
    assert bottles.installed(entry.app_id) is None


def test_uninstall_refuses_strange_registry_entries(bottles, tmp_path):
    program = WindowsProgram(str(setup_file(tmp_path)), "exe", product_name="Notepad++")
    entry = bottles.install(program)
    victim = tmp_path / "important.txt"
    victim.write_text("keep me")
    entry.extra["launchers"][0]["desktop"] = str(victim)
    entry.path = "../.."
    bottles.registry.add(entry)
    with pytest.raises(PorchError):
        bottles.uninstall(entry.app_id)
    assert victim.exists() and (tmp_path / "bottles").exists()


def test_bottles_not_set_up_yet(tmp_path):
    fake = FakeBottles(tmp_path / "bottles", new_fails="No runners found, please install one")
    installer = BottlesInstaller(
        registry=Registry(tmp_path / "r.json"), bottles_dir=tmp_path / "bottles", run=fake
    )
    program = WindowsProgram(str(setup_file(tmp_path)), "exe", product_name="Notepad++")
    with pytest.raises(BottlesNotReadyError):
        installer.install(program)


def test_lutris_for_game_launchers(monkeypatch):
    for name, slug in [
        ("EpicInstaller-15.17.1.msi", "epic-games-store"),
        ("GOG_Galaxy_2.0.exe", "gog-galaxy"),
        ("Battle.net-Setup.exe", "battlenet"),
        ("EAappInstaller.exe", "ea-app"),
        ("UbisoftConnectInstaller.exe", "ubisoft-connect"),
        ("Rockstar-Games-Launcher.exe", "rockstar-games-launcher"),
    ]:
        assert suggest(WindowsProgram(name, "exe")).lutris.slug == slug, name
    assert suggest(WindowsProgram("npp.8.6.Installer.x64.exe", "exe")).lutris is None
    game = LutrisGame("epic-games-store", "Epic Games Store")
    assert lutris_command(game) == ["flatpak", "run", LUTRIS_ID, "lutris:epic-games-store"]
    assert lutris_command(game, flatpak=False) == ["lutris", "lutris:epic-games-store"]
    with pytest.raises(PorchError):
        lutris_command(LutrisGame("x; rm -rf ~", "Evil"))


def test_every_lutris_entry_has_a_name():
    assert all(a["lutris"]["name"] for a in load_alternatives() if a.get("lutris"))


def test_cli_install_windows_and_remove(tmp_path, monkeypatch, capsys):
    import porch.core.wine as wine

    fake = FakeBottles(tmp_path / "bottles")
    monkeypatch.setenv("PORCH_BOTTLES_DIR", str(tmp_path / "bottles"))
    monkeypatch.setattr(wine, "_run", fake)
    monkeypatch.setattr("porch.core.windows.bottles_installed", lambda: True)
    path = setup_file(tmp_path)
    assert cli.main(["install", "--windows", "-y", str(path)]) == 0
    out = capsys.readouterr().out
    assert "is set up. In your app menu: Notepad++" in out
    assert cli.main(["remove", "-y", "windows.Notepad"]) == 0
    assert not (tmp_path / "bottles" / "Notepad").exists()
