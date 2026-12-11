# SPDX-License-Identifier: GPL-3.0-or-later
"""Porch's command-line interface: argument parsing and one function per command.

What the commands print is put together in :mod:`porch.cli_output`.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from porch import __version__
from porch.cli_output import (
    APPIMAGE_NOTICE,
    DEB_NOTICE,
    ProgressPrinter,
    ask,
    render_plan,
    render_report,
    render_windows_help,
    report_to_dict,
)
from porch.core.detect import load_source
from porch.core.download import fetch_flatpakref, is_web_link
from porch.core.errors import CancelledError, PorchError
from porch.core.inspect import inspect_bundle, inspect_file
from porch.core.installer import (
    SYSTEM,
    USER,
    Callbacks,
    FlatpakInstaller,
    InstallPlan,
    RemoteRequest,
)
from porch.core.log import setup_logging
from porch.core.preflight import (
    InstallStatus,
    add_flathub,
    classify_existing,
    flathub_configured,
    is_online,
    require_online,
)
from porch.core.units import format_size, plural
from porch.core.versions import compare_versions


def make_installer(args: argparse.Namespace) -> FlatpakInstaller:
    scope = SYSTEM if args.system else (USER if args.user else None)  # None = settings
    return FlatpakInstaller(scope=scope, path=args.installation)


def make_callbacks(args: argparse.Namespace, printer: ProgressPrinter, verb: str) -> Callbacks:
    def confirm_remote(req: RemoteRequest) -> bool:
        printer.finish()
        what = "the shared parts this app needs" if req.for_runtime else "this app"
        print(f"To get {what}, Porch needs to add the source “{req.name}” ({req.url}).")
        return ask("Add this source?", default=False, assume_yes=args.yes)

    def confirm_plan(plan: InstallPlan) -> bool:
        print(render_plan(plan))
        if args.dry_run:
            print("Dry run: nothing was changed.")
            return False
        return ask(f"{verb}?", default=True, assume_yes=args.yes)

    def warning(text: str) -> None:
        printer.finish()
        print(f"⚠ {text}")

    return Callbacks(
        confirm_remote=confirm_remote, confirm_plan=confirm_plan, progress=printer, warning=warning
    )


def _cancellable_and_sigint():
    """A Gio.Cancellable that Ctrl+C cancels, so transactions stop cleanly."""
    import signal

    from porch.core.flatpak_backend import load_flatpak

    _, _, Gio = load_flatpak()
    cancellable = Gio.Cancellable()
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda *_args: cancellable.cancel())
    return cancellable, lambda: signal.signal(signal.SIGINT, previous)


def _run_transaction(args: argparse.Namespace, printer: ProgressPrinter, start) -> int | None:
    """Run ``start(cancellable)`` with Ctrl+C wired to Cancel.

    Returns ``None`` when it finished, or the exit code when it stopped early
    (a dry run, a "no" to a question, or Ctrl+C).
    """
    cancellable, restore = _cancellable_and_sigint()
    try:
        start(cancellable)
    except CancelledError as exc:
        printer.finish()
        if args.dry_run:
            return 0
        print(exc.message)
        return 1
    finally:
        restore()
    printer.finish()
    return None


# --- porch inspect -----------------------------------------------------------------


def cmd_inspect(args: argparse.Namespace) -> int:
    if is_web_link(args.file):
        args.file = str(fetch_flatpakref(args.file))
    report = inspect_file(args.file, online=not args.offline)
    if args.json:
        print(json.dumps(report_to_dict(report), indent=2, ensure_ascii=False))
    else:
        print(render_report(report))
    return 0


# --- porch install -----------------------------------------------------------------


def cmd_install(args: argparse.Namespace) -> int:
    if is_web_link(args.file):
        args.file = str(fetch_flatpakref(args.file))
    source = load_source(args.file)
    if source.is_windows:
        if args.windows:
            return install_windows(source, args)
        print(render_windows_help(source))
        return 1
    if source.is_deb:
        return install_deb(source, args)
    if source.is_appimage:
        return install_appimage(source, args)
    return install_flatpak(source, args)


def install_flatpak(ref, args: argparse.Namespace) -> int:
    """A ``.flatpakref`` or ``.flatpak`` bundle."""
    installer = make_installer(args)
    name = ref.title.removesuffix(" from flathub") or ref.name
    if ref.is_bundle and not ref.signed:
        print("⚠ This app file isn't signed: Porch can't check who made it or whether it was")
        print("  changed. Only continue if you got it straight from the developer.")
        if not ask("Continue anyway?", default=False, assume_yes=args.yes):
            return 1
    if not ref.is_bundle:
        require_online(ref.url, online=is_online)
    file_version = inspect_bundle(ref).details.version if ref.is_bundle else ""
    existing = classify_existing(installer.state(ref), file_version, ref.is_bundle)
    action = _flatpak_action(existing, name, args)
    if action is None:
        return 0

    updating = action == "update"
    printer = ProgressPrinter()
    callbacks = make_callbacks(args, printer, "Update" if updating else "Install")
    print(f"{'Updating' if updating else 'Installing'} {name} {installer.label}:")

    def start(cancellable) -> None:
        if updating and not ref.is_bundle:
            installer.update(ref, callbacks, cancellable)
        else:  # a newer bundle updates by replacing the installed copy
            installer.install(ref, callbacks, cancellable, reinstall=updating)

    stopped = _run_transaction(args, printer, start)
    if stopped is not None:
        return stopped
    print(f"✔ {name} is {'updated' if updating else 'installed'}.")
    return 0


def _flatpak_action(existing, name: str, args: argparse.Namespace) -> str | None:
    """``"install"``, ``"update"``, or ``None`` when there's nothing to do."""
    version = existing.installed_version
    if existing.status == InstallStatus.NOT_INSTALLED:
        return "install"
    if existing.status == InstallStatus.OLDER_FILE:
        print(
            f"A newer version of {name} ({version}) is already installed. This file has "
            f"version {existing.file_version}, so Porch won't replace it."
        )
        return None
    installed = f" (version {version})" if version else ""
    if existing.status == InstallStatus.UPDATE_AVAILABLE:
        print(f"{name} is already installed{installed}, and an update is available.")
        return "update" if ask("Update it now?", default=True, assume_yes=args.yes) else None
    if existing.status == InstallStatus.UP_TO_DATE:
        print(f"{name} is already installed{installed}. Nothing to do.")
    else:
        print(
            f"{name} is already installed{installed} (Porch couldn't check for updates). "
            "Nothing to do."
        )
    return None


def install_appimage(info, args: argparse.Namespace) -> int:
    from porch.core.appimage import AppImageInstaller, fuse_status

    installer = AppImageInstaller()
    print(f"{info.name} {info.version}".strip() + f" ({format_size(info.size)}, AppImage)")
    print(APPIMAGE_NOTICE)
    if not ask("Install it anyway?", default=False, assume_yes=args.yes):
        return 1
    existing = installer.installed(info.app_id)
    if existing:
        cmp = compare_versions(info.version, existing.version) if info.version else 0
        if cmp < 0:
            print(
                f"A newer version ({existing.version}) is already installed. "
                "Porch won't replace it with an older one."
            )
            return 0
        if cmp == 0:
            print(f"{info.name} is already installed ({existing.path}). Nothing to do.")
            return 0
        print(f"Updating {info.name} from {existing.version} to {info.version}.")
    status = fuse_status(info)
    no_fuse = False
    if not status.ok:
        print(f"⚠ {status.message}")
        if status.fix_command:
            print(f"  To install FUSE yourself: {status.fix_command}")
        no_fuse = ask("Set the app up to work without FUSE?", default=True, assume_yes=args.yes)
    if args.dry_run:
        print(f"Dry run: would copy it to {installer.folder} and add a menu entry.")
        return 0
    printer = ProgressPrinter()
    entry = installer.install(info, no_fuse=no_fuse, progress=printer.simple)
    printer.finish()
    print(f"✔ {info.name} is installed: {entry.path}")
    print("  It's in your app menu now.")
    return 0


def install_windows(program, args: argparse.Namespace) -> int:
    """Set a Windows program up with Lutris or Bottles (``porch install --windows``)."""
    from porch.core.download import flathub_ref_url
    from porch.core.windows import (
        HONESTY,
        LUTRIS_HONESTY,
        bottles_installed,
        lutris_installed,
        suggest,
    )
    from porch.core.wine import BOTTLES_ID, LUTRIS_ID, BottlesInstaller, install_with_lutris

    suggestion = suggest(program)
    lutris = suggestion.lutris
    if not program.product_name and suggestion.windows_name:
        program.product_name = suggestion.windows_name  # "Notepad++", not "npp.8.6.Installer"
    app_id, helper = (LUTRIS_ID, "Lutris") if lutris else (BOTTLES_ID, "Bottles")
    print(LUTRIS_HONESTY.format(name=lutris.name) if lutris else f"Note: {HONESTY}")
    if not ask(f"Set up “{program.name}” with {helper}?", default=True, assume_yes=args.yes):
        return 1
    if args.dry_run:
        print("Dry run: nothing was changed.")
        return 0
    if not (lutris_installed() if lutris else bottles_installed()):
        print(f"{helper} isn't installed yet. Porch installs it first, from Flathub.")
        stopped = install_flatpak(load_source(fetch_flatpakref(flathub_ref_url(app_id))), args)
        if stopped:
            return stopped
    if lutris:
        install_with_lutris(lutris)
        print(f"✔ Lutris is installing {lutris.name}. Follow the steps in its window.")
        return 0
    printer = ProgressPrinter()
    entry = BottlesInstaller().install(program, progress=printer.simple)
    printer.finish()
    names = [launcher["name"] for launcher in entry.extra["launchers"]]
    if names:
        print(f"✔ {program.name} is set up. In your app menu: {', '.join(names)}")
    else:
        print(f"⚠ {program.name}'s installer ran, but Porch didn't find what it installed.")
        print("  If it's still open, finish it; Porch's Installed Apps can look again.")
    return 0


def install_deb(pkg, args: argparse.Namespace) -> int:
    from porch.core.deb import check_compatibility, find_flathub_alternative
    from porch.core.packagekit import DebInstaller

    print(f"{pkg.package} {pkg.version} ({pkg.architecture}): {pkg.summary}")
    if pkg.maintainer:
        print(f"  Maintainer: {pkg.maintainer}")
    if pkg.depends:
        more = " …" if len(pkg.depends) > 8 else ""
        print(f"  Needs: {', '.join(pkg.depends[:8]) + more}")
    compat = check_compatibility(pkg)
    if not compat.ok:
        for problem in compat.problems:
            print(f"✘ {problem}")
        return 1
    print(DEB_NOTICE)
    if pkg.scripts:
        print(f"  This package runs these setup scripts as root: {', '.join(pkg.scripts)}")
    alt = find_flathub_alternative(pkg) if not args.dry_run else None
    if alt:
        print(f"💡 {alt.name} is also on Flathub, where it runs in a sandbox. Safer:")
        print(f"   porch {alt.flatpakref_url}   (or download that file and open it)")
    if not ask("Install this Debian package anyway?", default=False, assume_yes=args.yes):
        return 1
    if args.dry_run:
        print("Dry run: nothing was changed.")
        return 0
    printer = ProgressPrinter()
    DebInstaller().install(pkg, progress=printer.simple)
    printer.finish()
    print(f"✔ {pkg.package} is installed.")
    return 0


# --- porch remove ------------------------------------------------------------------


def cmd_remove(args: argparse.Namespace) -> int:
    from porch.core.appimage import AppImageInstaller
    from porch.core.packagekit import DebInstaller
    from porch.core.wine import BottlesInstaller

    bottles = BottlesInstaller()
    if bottles.installed(args.app_id):
        question = f"Remove the Windows program {args.app_id} and its Windows space (bottle)?"
        if not ask(question, default=True, assume_yes=args.yes):
            return 1
        entry = bottles.uninstall(args.app_id)
        print(f"✔ {entry.name} was removed (menu entries and its bottle).")
        return 0

    appimages = AppImageInstaller()
    if appimages.installed(args.app_id):
        question = f"Remove the AppImage {args.app_id}?"
        if not ask(question, default=True, assume_yes=args.yes):
            return 1
        entry = appimages.uninstall(args.app_id)
        print(f"✔ {entry.name} was removed (file, menu entry and icon).")
        return 0

    debs = DebInstaller()
    if debs.installed(args.app_id):
        question = f"Remove the Debian package {args.app_id}? (needs your password)"
        if not ask(question, default=True, assume_yes=args.yes):
            return 1
        printer = ProgressPrinter()
        debs.uninstall(args.app_id, progress=printer.simple)
        printer.finish()
        print(f"✔ {args.app_id} was removed.")
        return 0

    installer = make_installer(args)
    printer = ProgressPrinter()
    callbacks = make_callbacks(args, printer, "Remove")
    stopped = _run_transaction(
        args,
        printer,
        lambda cancellable: installer.remove(
            args.app_id, callbacks, cancellable, branch=args.branch
        ),
    )
    if stopped is not None:
        return stopped
    print(f"✔ {args.app_id} was removed.")
    if args.delete_data:
        from porch.core.installed import delete_app_data

        freed = delete_app_data(args.app_id)
        print(
            f"✔ Deleted its saved data ({format_size(freed)})."
            if freed
            else "It had no saved data."
        )
    return 0


# --- porch list / cleanup / setup-flathub / integrate / gui ----------------------------


def _installers_for(args: argparse.Namespace):
    from porch.core.installed import default_installers

    if args.installation or args.system or args.user:
        return [make_installer(args)]
    return default_installers()


def cmd_list(args: argparse.Namespace) -> int:
    from porch.core.installed import filter_apps, list_installed

    apps = filter_apps(list_installed(_installers_for(args)), args.search or "")
    if args.json:
        print(json.dumps([vars(a) for a in apps], indent=2, ensure_ascii=False))
        return 0
    if not apps:
        print("No apps found.")
        return 0
    width = max(len(a.name) for a in apps)
    for a in apps:
        size = format_size(a.installed_size) if a.installed_size else ""
        print(
            f"{a.name:<{width}}  {a.version or '-':<12} {size:>9}  {a.kind_label} "
            f"({a.scope_label})  {a.app_id}"
        )
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    from porch.core.store import search_apps

    apps = search_apps(" ".join(args.words))
    if args.json:
        print(json.dumps([vars(a) for a in apps], indent=2, ensure_ascii=False))
        return 0
    if not apps:
        print("No apps found on Flathub.")
        return 0
    width = max(len(a.name) for a in apps)
    for a in apps:
        mark = " ✔" if a.verified else "  "
        print(f"{a.name:<{width}}{mark}  {a.app_id}  {a.summary}")
    print(f"\nTo install one: porch install {apps[0].ref_url}")
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    from porch.core.installed import find_unused_runtimes

    installer = make_installer(args)
    unused = find_unused_runtimes(installer)
    if not unused:
        print("Nothing to clean up: every shared part is still used by an app.")
        return 0
    total = format_size(sum(u.installed_size for u in unused))
    print(
        f"{plural(len(unused), 'shared part')} {'isn' if len(unused) == 1 else 'aren'}'t "
        f"used by any app any more ({total}):"
    )
    for u in unused:
        print(f"  {u.name}  ({format_size(u.installed_size)})")
    if args.dry_run or not ask("Remove them?", default=True, assume_yes=args.yes):
        return 0
    printer = ProgressPrinter()
    installer.remove_refs([u.ref for u in unused], Callbacks(progress=printer))
    printer.finish()
    print(f"✔ Freed about {total}.")
    return 0


def cmd_setup_flathub(args: argparse.Namespace) -> int:
    installer = make_installer(args)
    if flathub_configured(installer):
        print(f"Flathub is already set up ({installer.label}).")
        return 0
    print("Flathub is the biggest app store for Linux. Porch can add it as a source, so")
    print(f"apps from flathub.org can be installed ({installer.label}).")
    if not ask("Set up Flathub?", default=True, assume_yes=args.yes):
        return 1
    add_flathub(installer)
    print("✔ Flathub is set up.")
    return 0


def cmd_integrate(args: argparse.Namespace) -> int:
    from porch.core import integration

    if args.undo:
        log = integration.remove_desktop_integration()
    else:
        log = integration.install_desktop_integration(make_default=not args.no_default)
    for line in log:
        print(f"✔ {line}")
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    from porch.gui.application import run

    return run(list(args.files))


# --- argument parsing --------------------------------------------------------------


def _scope_args(p: argparse.ArgumentParser) -> None:
    group = p.add_mutually_exclusive_group()
    group.add_argument("--user", action="store_true", help="just for you (default)")
    group.add_argument("--system", action="store_true", help="for everyone (needs admin)")
    group.add_argument("--installation", metavar="PATH", help=argparse.SUPPRESS)
    p.add_argument("-y", "--yes", action="store_true", help="answer yes to every question")
    p.add_argument("--dry-run", action="store_true", help="show what would happen, change nothing")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="porch", description="A friendly, step-by-step installer for Linux apps."
    )
    parser.add_argument("--version", action="version", version=f"Porch {__version__}")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="print debug messages (they always go to the log file)",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("inspect", help="show what an app file is, without installing it")
    p.add_argument("file", help="an app file or a .flatpakref link")
    p.add_argument("--offline", action="store_true", help="only read the file itself")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("install", help="install an app from a downloaded file or link")
    p.add_argument("file", help="a .flatpakref, .flatpak, .AppImage or .deb file")
    p.add_argument(
        "--windows",
        action="store_true",
        help="a Windows .exe/.msi: set it up with Bottles (or Lutris, for game launchers)",
    )
    _scope_args(p)
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("remove", help="remove an installed app")
    p.add_argument("app_id", help="the app's ID, e.g. org.gnome.Calculator")
    p.add_argument("--branch", help="which version, if several are installed")
    p.add_argument(
        "--delete-data",
        action="store_true",
        help="also delete the app's saved data in ~/.var/app (off by default)",
    )
    _scope_args(p)
    p.set_defaults(func=cmd_remove)

    p = sub.add_parser("integrate", help="make Porch open app files on double-click")
    p.add_argument(
        "--no-default",
        action="store_true",
        help="add Porch to the app menu, but don't make it the default",
    )
    p.add_argument("--undo", action="store_true", help="remove Porch's launcher again")
    p.set_defaults(func=cmd_integrate)

    p = sub.add_parser("list", help="list installed apps")
    p.add_argument("search", nargs="?", help="only show apps matching these words")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    _scope_args(p)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("search", help="find apps on Flathub")
    p.add_argument("words", nargs="+", help="an app's name, or what it should do")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("cleanup", help="remove shared parts no app uses any more")
    _scope_args(p)
    p.set_defaults(func=cmd_cleanup)

    p = sub.add_parser("setup-flathub", help="add Flathub as an app source")
    _scope_args(p)
    p.set_defaults(func=cmd_setup_flathub)

    p = sub.add_parser("gui", help="open the graphical installer (the default)")
    p.add_argument("files", nargs="*", help="app files to open")
    p.set_defaults(func=cmd_gui)
    parser.commands = frozenset(sub.choices)  # for main(): is argv[0] a command or a file?
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    debug = "--debug" in argv
    if debug:
        argv.remove("--debug")
    parser = build_parser()
    # "porch" or "porch FILE…" opens the graphical installer.
    if not argv or (argv[0] not in parser.commands and not argv[0].startswith("-")):
        argv = ["gui", *argv]
    args = parser.parse_args(argv)
    args.debug = debug
    setup_logging(debug=debug)
    log = logging.getLogger("porch.cli")
    log.debug("porch %s, argv=%s", __version__, argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except PorchError as exc:
        log.warning("%s (%s)", exc.message, exc.details)
        print(f"Porch: {exc.message}", file=sys.stderr)
        if exc.details:
            print(f"  (details: {exc.details})", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
