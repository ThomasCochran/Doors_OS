# SPDX-License-Identifier: GPL-3.0-or-later
"""Set up Windows programs with Bottles or Lutris, so the person doesn't have to.

Without Porch, running a Windows program means opening Bottles, making a
"bottle", finding the installer, running it, and adding the program to the
menu, all by hand. Porch does these steps itself:

* **Bottles** (most programs): Porch makes a separate Windows space (a bottle)
  just for the program, runs its installer there (or copies a program that
  needs no installing), and adds what it installed to the app menu. The bottle
  is listed in Installed Apps and removed with it.
* **Lutris** (game launchers like Epic, GOG Galaxy, Battle.net): Lutris has
  install scripts, tested by its community, that set these up with the fixes
  they need. Porch starts the right script; Lutris downloads and installs it.

Both are Flatpak apps from Flathub; Porch talks to them through their own
command-line tools (``bottles-cli`` and ``lutris lutris:<game>``).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from porch.core.appimage import _update_desktop_database, applications_dir, desktop_value
from porch.core.appimage import quote_exec_arg as _quote
from porch.core.errors import PorchError
from porch.core.log import get_logger
from porch.core.registry import Registry, RegistryEntry
from porch.core.shortcuts import remove_desktop_shortcut

log = get_logger("wine")

BOTTLES_ID = "com.usebottles.bottles"
LUTRIS_ID = "net.lutris.Lutris"
KIND = "windows"
LAUNCHER_PREFIX = "porch-windows-"

# Start Menu entries that aren't the program itself.
NOT_A_PROGRAM = re.compile(
    r"uninstall|deinstall|remove|readme|read me|release notes|changelog|license|licence|"
    r"manual|help|documentation|website|on the web|homepage|support|register",
    re.I,
)
INSTALLER_NAME = re.compile(r"setup|install|instal{1,2}er|\binst\b", re.I)
# Signatures of the common installer makers, found inside the .exe.
INSTALLER_MARKERS = (
    b"Inno Setup",
    b"Nullsoft.NSIS",
    b"NullsoftInst",
    b"InstallShield",
    b"WixBundle",
    b"Squirrel",
    b"7zS.sfx",
)
START_MENU_DIRS = (
    "drive_c/ProgramData/Microsoft/Windows/Start Menu",
    "drive_c/users/*/AppData/Roaming/Microsoft/Windows/Start Menu",
    "drive_c/users/*/Start Menu",
)

Runner = Callable[[list[str]], subprocess.CompletedProcess]


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    log.info("running %s", cmd)
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _start(cmd: list[str]) -> None:
    """Start a program and don't wait for it."""
    log.info("starting %s", cmd)
    try:
        subprocess.Popen(
            cmd,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise PorchError("The program couldn't be started.", str(exc)) from exc


def _need_flatpak() -> None:
    if not shutil.which("flatpak"):
        raise PorchError("Flatpak isn't installed, so Porch can't use Bottles or Lutris.")


# --- telling installers from programs -------------------------------------------------


def is_installer(program) -> bool:
    """Does this file install something (True), or is it the program itself (False)?

    ``.msi`` files are always installers. For ``.exe`` files Porch looks for the
    signature of a common installer maker inside the file, then at its name
    ("Setup", "Installer"). A program that's neither is copied and run as it is.
    """
    if program.kind == "msi":
        return True
    if getattr(program, "installer_type", ""):
        return True
    text = f"{Path(program.path).name} {program.description} {program.product_name}"
    return bool(INSTALLER_NAME.search(text))


def installer_type(data: bytes) -> str:
    """Which installer maker built this .exe (``""`` if none Porch knows)."""
    for marker in INSTALLER_MARKERS:
        if marker in data:
            return marker.decode()
    return ""


def bottle_name(program) -> str:
    """A bottle name made of safe characters only, so it's also its folder name."""
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", program.name).strip("-_")
    return name[:60] or "Windows-program"


# --- reading Windows shortcuts (.lnk) ---------------------------------------------------

LNK_HEADER = b"\x4c\x00\x00\x00\x01\x14\x02\x00"
_TARGET = re.compile(rb"[A-Za-z]:\\[^\x00-\x1f\"*<>?|]{1,259}")


def lnk_target(data: bytes) -> str:
    """The Windows path a .lnk points to, or ``""`` if Porch can't tell.

    Only a best guess (Porch doesn't parse the whole format): the first full path
    in the file, in either 8-bit or UTF-16 text.
    """
    if not data.startswith(LNK_HEADER):
        return ""
    for text in (data, data.decode("utf-16-le", "ignore").encode("latin-1", "ignore")):
        match = _TARGET.search(text)
        if match:
            return match.group(0).decode("latin-1")
    return ""


def is_program_shortcut(path: Path) -> bool:
    if NOT_A_PROGRAM.search(path.stem):
        return False
    try:
        target = lnk_target(path.read_bytes()[: 64 * 1024])
    except OSError:
        return False
    # Shortcuts to web pages, text files or folders aren't programs.
    return not target or target.lower().endswith((".exe", ".bat", ".com"))


# --- Bottles -------------------------------------------------------------------------


def bottles_folder() -> Path:
    override = os.environ.get("PORCH_BOTTLES_DIR")
    if override:
        return Path(override)
    return Path.home() / ".var" / "app" / BOTTLES_ID / "data" / "bottles" / "bottles"


class BottlesNotReadyError(PorchError):
    """Bottles is installed but hasn't downloaded its Windows tools yet."""


@dataclass
class Launcher:
    name: str
    target: str  # a .lnk or .exe inside the bottle
    desktop_file: str = ""


class BottlesInstaller:
    """Installs Windows programs into their own bottle, and removes them again."""

    def __init__(
        self,
        registry: Registry | None = None,
        apps_dir: Path | None = None,
        bottles_dir: Path | None = None,
        run: Runner | None = None,
        start: Callable[[list[str]], None] | None = None,
        wait_for_shortcuts: float = 20.0,
    ):
        self.registry = registry or Registry()
        self.apps_dir = Path(apps_dir) if apps_dir else applications_dir()
        self.bottles_dir = Path(bottles_dir) if bottles_dir else bottles_folder()
        self.run = run or _run
        self.start = start or _start
        self.wait_for_shortcuts = wait_for_shortcuts

    # The command line, through the Flatpak.

    def cli(self, *args: str, share: str | None = None) -> list[str]:
        cmd = ["flatpak", "run", "--command=bottles-cli"]
        if share:
            # Let Bottles see the folder the file is in (read-only), wherever it is.
            cmd.append(f"--filesystem={share}:ro")
        return [*cmd, BOTTLES_ID, *args]

    def launch_command(self, bottle: str, target: str) -> list[str]:
        return self.cli("run", "-b", bottle, "-e", target)

    def _check(self, result: subprocess.CompletedProcess, what: str, setup: bool = False) -> None:
        if result.returncode == 0:
            return
        output = f"{result.stdout}\n{result.stderr}".strip()
        # A new bottle needs a Windows runner, which Bottles downloads on its first start.
        if setup and re.search(r"runner|component|not ready|onboard|first run", output, re.I):
            raise BottlesNotReadyError(
                "Bottles needs to finish its one-time setup first.",
                output,
            )
        raise PorchError(what, output)

    # Bottles and their files.

    def bottle_path(self, bottle: str) -> Path:
        """The folder of ``bottle``; refuses names that could point anywhere else."""
        if not re.fullmatch(r"[A-Za-z0-9_-]+", bottle):
            raise PorchError("That isn't a bottle Porch made.", repr(bottle))
        return self.bottles_dir / bottle

    def free_name(self, wanted: str) -> str:
        name, n = wanted, 2
        while self.bottle_path(name).exists() or self.registry.get(f"{KIND}.{name}"):
            name, n = f"{wanted}-{n}", n + 1
        return name

    def shortcuts(self, bottle: str) -> set[Path]:
        base = self.bottle_path(bottle)
        found = set()
        for pattern in START_MENU_DIRS:
            for folder in base.glob(pattern):
                found.update(p for p in folder.rglob("*.lnk") if p.is_file())
        return found

    def installed(self, app_id: str) -> RegistryEntry | None:
        entry = self.registry.get(app_id)
        return entry if entry and entry.kind == KIND else None

    # Installing.

    def install(self, program, progress=None, cancellable=None) -> RegistryEntry:
        """Make a bottle for ``program`` and install it there.

        Returns the registry entry; its ``extra["launchers"]`` is empty if Porch
        couldn't find what the installer added (see :meth:`rescan`).
        """

        def step(fraction: float, text: str) -> None:
            if progress:
                progress(fraction, text)

        def check_cancel() -> None:
            if cancellable is not None and cancellable.is_cancelled():
                from porch.core.errors import CancelledError

                raise CancelledError("The installation was cancelled.")

        _need_flatpak()
        name = program.name
        source = Path(program.path)
        bottle = self.free_name(bottle_name(program))
        app_id = f"{KIND}.{bottle}"

        step(0.05, f"Making a separate Windows space for {name}")
        self._check(
            self.run(self.cli("new", "--bottle-name", bottle, "--environment", "application")),
            "Bottles couldn't make a Windows space for this program.",
            setup=True,
        )
        path = self.bottle_path(bottle)
        if not path.is_dir():
            raise PorchError(
                "Bottles didn't make the Windows space Porch asked for.", f"missing {path}"
            )
        check_cancel()

        before: set[Path] = set()
        if is_installer(program):
            before = self.shortcuts(bottle)
            step(0.3, f"Running the {name} installer. Follow its steps in the window that opens.")
            result = self.run(
                self.cli("run", "-b", bottle, "-e", str(source), share=str(source.parent))
            )
            # Installers often end with codes that aren't failures ("restart needed"), and
            # one closed half-way is no reason to stop: what counts is what it installed.
            if result.returncode != 0:
                log.info("installer ended with %s: %s", result.returncode, result.stderr[-2000:])
            step(0.8, f"Looking for what {name} installed")
            launchers = self._new_launchers(bottle, before, wait=self.wait_for_shortcuts)
        else:
            step(0.4, f"Copying {name} into its Windows space")
            folder = path / "drive_c" / "Program Files" / bottle
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / source.name
            try:
                shutil.copyfile(source, target)
            except OSError as exc:
                raise PorchError(f"Porch couldn't copy {source.name}.", str(exc)) from exc
            launchers = [Launcher(name, str(target))]

        step(0.9, f"Adding {name} to your app menu")
        entry = RegistryEntry(
            app_id=app_id,
            kind=KIND,
            name=name,
            version=program.version,
            path=bottle,
            installed_size=_folder_size(path),
            extra={
                "runner": "bottles",
                "bottle": bottle,
                "installer": source.name,
                "summary": "Windows program, runs with Bottles",
                "launchers": [],
                # Shortcuts the new bottle already had: not the program's (see rescan).
                "preexisting": sorted(str(p) for p in before),
            },
        )
        self._add_launchers(entry, launchers)
        self.registry.add(entry)
        step(1.0, "Done")
        log.info("installed Windows program %s in bottle %s", name, bottle)
        return entry

    def _new_launchers(self, bottle: str, before: set[Path], wait: float) -> list[Launcher]:
        """Programs whose Start Menu shortcut appeared since ``before``.

        Some installers start a helper and return before it's done, so Porch keeps
        looking for a little while.
        """
        deadline = time.monotonic() + wait
        while True:
            new = sorted(p for p in self.shortcuts(bottle) - before if is_program_shortcut(p))
            if new or time.monotonic() >= deadline:
                break
            time.sleep(1)
        return [Launcher(p.stem, str(p)) for p in new]

    def rescan(self, app_id: str) -> RegistryEntry:
        """Look again for what the installer added (after it really finished)."""
        entry = self.installed(app_id)
        if entry is None:
            raise PorchError(f"“{app_id}” isn't a Windows program Porch set up.")
        known = {launcher["target"] for launcher in entry.extra.get("launchers", [])}
        known.update(entry.extra.get("preexisting", []))
        launchers = self._new_launchers(entry.path, {Path(t) for t in known}, wait=0)
        self._add_launchers(entry, launchers)
        entry.installed_size = _folder_size(self.bottle_path(entry.path))
        self.registry.add(entry)
        return entry

    def _add_launchers(self, entry: RegistryEntry, launchers: list[Launcher]) -> None:
        records = entry.extra.setdefault("launchers", [])
        for launcher in launchers:
            n = len(records) + 1
            desktop = self.apps_dir / f"{LAUNCHER_PREFIX}{entry.path}-{n}.desktop"
            self._write_desktop_file(desktop, entry, launcher)
            launcher.desktop_file = str(desktop)
            records.append(
                {"name": launcher.name, "target": launcher.target, "desktop": str(desktop)}
            )
        if records:
            entry.desktop_file = records[0]["desktop"]
            _update_desktop_database(self.apps_dir)

    def _write_desktop_file(self, path: Path, entry: RegistryEntry, launcher: Launcher) -> None:
        exec_line = " ".join(_quote(a) for a in self.launch_command(entry.path, launcher.target))
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={desktop_value(launcher.name)}",
            f"Comment={desktop_value(f'Windows program, runs with Bottles ({entry.name})')}",
            f"Exec={exec_line}",
            "Icon=application-x-ms-dos-executable",
            "Categories=Wine;",
            f"X-Porch-AppId={entry.app_id}",
            "X-Porch-Windows=true",
        ]
        self.apps_dir.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Using and removing.

    def launch(self, app_id: str) -> None:
        entry = self.installed(app_id)
        launchers = entry.extra.get("launchers", []) if entry else []
        if not launchers:
            raise PorchError(f"Porch doesn't know how to start “{app_id}”.")
        _need_flatpak()
        self.start(self.launch_command(entry.path, launchers[0]["target"]))

    def removable_files(self, entry: RegistryEntry) -> list[Path]:
        """Menu entries Porch wrote for ``entry``, and nothing else (the registry is a
        plain file: if it were edited, it must not make Porch delete other files)."""
        safe = []
        for launcher in entry.extra.get("launchers", []):
            path = Path(launcher.get("desktop", ""))
            if (
                path.parent == self.apps_dir
                and path.name.startswith(LAUNCHER_PREFIX)
                and path.suffix == ".desktop"
            ):
                safe.append(path)
        return safe

    def uninstall(self, app_id: str) -> RegistryEntry:
        entry = self.installed(app_id)
        if entry is None:
            raise PorchError(f"“{app_id}” isn't a Windows program Porch set up.")
        for path in self.removable_files(entry):
            remove_desktop_shortcut(path.name, f"X-Porch-AppId={app_id}")
            path.unlink(missing_ok=True)
        bottle = self.bottle_path(entry.path)
        if bottle.exists():
            if bottle.is_symlink() or bottle.resolve().parent != self.bottles_dir.resolve():
                raise PorchError(
                    "Porch won't delete that folder because it isn't where it expects.",
                    str(bottle),
                )
            try:
                shutil.rmtree(bottle)
            except OSError as exc:
                raise PorchError(
                    "The program's Windows space couldn't be deleted.", str(exc)
                ) from exc
        self.registry.remove(app_id)
        _update_desktop_database(self.apps_dir)
        log.info("removed Windows program %s (bottle %s)", entry.name, entry.path)
        return entry


def _folder_size(path: Path) -> int:
    from porch.core.installed import folder_size

    return folder_size(path) if path.is_dir() else 0


# --- Lutris -------------------------------------------------------------------------


@dataclass(frozen=True)
class LutrisGame:
    """A game (or game launcher) that Lutris has an install script for."""

    slug: str  # as on lutris.net/games/<slug>
    name: str


def lutris_command(game: LutrisGame, flatpak: bool = True, which=shutil.which) -> list[str]:
    """The command that starts Lutris's install script for ``game``.

    ``flatpak``: use the Flathub version (the one Porch installs); otherwise a
    Lutris from the system's own packages.
    """
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", game.slug):
        raise PorchError("That isn't a Lutris game Porch knows.", repr(game.slug))
    url = f"lutris:{game.slug}"
    if flatpak and which("flatpak"):
        return ["flatpak", "run", LUTRIS_ID, url]
    if which("lutris"):
        return ["lutris", url]
    raise PorchError("Lutris isn't installed.")


def install_with_lutris(
    game: LutrisGame, flatpak: bool = True, start: Callable[[list[str]], None] | None = None
) -> None:
    """Start Lutris's install script; Lutris downloads and installs the game itself."""
    (start or _start)(lutris_command(game, flatpak))
