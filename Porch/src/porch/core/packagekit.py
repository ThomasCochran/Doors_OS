# SPDX-License-Identifier: GPL-3.0-or-later
"""Installing and removing system packages through PackageKit (over D-Bus).

PackageKit resolves dependencies and asks for the administrator password
(polkit) itself, so Porch never runs ``sudo`` or ``dpkg`` directly. The
D-Bus transport is swappable so the logic can be tested without PackageKit.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from porch.core.errors import CancelledError, PorchError
from porch.core.log import get_logger
from porch.core.registry import Registry, RegistryEntry

log = get_logger("packagekit")

BUS_NAME = "org.freedesktop.PackageKit"
OBJECT_PATH = "/org/freedesktop/PackageKit"
TRANSACTION_IFACE = "org.freedesktop.PackageKit.Transaction"

EXIT_SUCCESS, EXIT_FAILED, EXIT_CANCELLED = 1, 2, 3
FILTER_INSTALLED = 1 << 2
FLAG_NONE = 0

# PkStatusEnum → words people understand
STATUS_TEXT = {
    2: "Waiting",
    3: "Setting up",
    5: "Checking what's needed",
    8: "Downloading",
    9: "Installing",
    10: "Removing",
    11: "Cleaning up",
    14: "Checking dependencies",
    16: "Checking signatures",
    18: "Committing changes",
    25: "Waiting for other software to finish",
    30: "Copying files",
    34: "Waiting for permission",
}

ProgressFn = Callable[[float, str], None]


class Transport:
    """One PackageKit transaction. Subclasses: DBusTransport (real), fakes in tests."""

    def run(
        self,
        method: str,
        signature: str,
        args: tuple,
        on_signal: Callable[[str, tuple], None],
        on_percentage: Callable[[int, int], None],
        cancellable=None,
    ) -> None:
        raise NotImplementedError


class DBusTransport(Transport):
    def __init__(self):
        from gi.repository import Gio

        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

    def run(self, method, signature, args, on_signal, on_percentage, cancellable=None):
        from gi.repository import Gio, GLib

        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        try:
            manager = Gio.DBusProxy.new_sync(
                self.bus, Gio.DBusProxyFlags.NONE, None, BUS_NAME, OBJECT_PATH, BUS_NAME, None
            )
            (path,) = manager.call_sync(
                "CreateTransaction", None, Gio.DBusCallFlags.NONE, -1, None
            ).unpack()
            tx = Gio.DBusProxy.new_sync(
                self.bus, Gio.DBusProxyFlags.NONE, None, BUS_NAME, path, TRANSACTION_IFACE, None
            )
            loop = GLib.MainLoop.new(ctx, False)

            def signal(_proxy, _sender, name, params):
                on_signal(name, params.unpack())
                if name in ("Finished", "Destroy"):
                    loop.quit()

            def props(proxy, _changed, _invalid):
                pct = proxy.get_cached_property("Percentage")
                status = proxy.get_cached_property("Status")
                on_percentage(pct.unpack() if pct else 101, status.unpack() if status else 0)

            tx.connect("g-signal", signal)
            tx.connect("g-properties-changed", props)
            if cancellable is not None:
                cancellable.connect(
                    lambda *_args: tx.call(
                        "Cancel", None, Gio.DBusCallFlags.NONE, -1, None, None, None
                    )
                )
            tx.call_sync(
                method,
                GLib.Variant(f"({signature})", args),
                Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION,
                -1,
                None,
            )
            loop.run()
        except GLib.Error as exc:
            text = str(exc.message)
            if "NotAuthorized" in text or "dismissed" in text.lower():
                raise CancelledError(
                    "You didn't give permission, so nothing was changed.", text
                ) from exc
            if "ServiceUnknown" in text or "was not provided" in text:
                raise PorchError("PackageKit isn't available on this computer.", text) from exc
            raise PorchError("The system package manager reported a problem.", text) from exc
        finally:
            ctx.pop_thread_default()


@dataclass
class _Result:
    exit: int = 0
    error: tuple[int, str] | None = None
    packages: list[tuple[int, str, str]] | None = None


class PackageKitClient:
    def __init__(self, transport_factory: Callable[[], Transport] | None = None):
        self.transport_factory = transport_factory or DBusTransport

    def _run(
        self,
        method: str,
        signature: str,
        args: tuple,
        progress: ProgressFn | None = None,
        cancellable=None,
    ) -> _Result:
        result = _Result(packages=[])

        def on_signal(name: str, params: tuple) -> None:
            if name == "ErrorCode":
                result.error = (params[0], params[1])
            elif name == "Finished":
                result.exit = params[0]
            elif name == "Package":
                result.packages.append(params)

        def on_percentage(pct: int, status: int) -> None:
            if progress:
                progress(
                    min(pct, 100) / 100 if pct <= 100 else 0.0, STATUS_TEXT.get(status, "Working")
                )

        log.info("PackageKit %s %s", method, args)
        self.transport_factory().run(method, signature, args, on_signal, on_percentage, cancellable)
        if result.exit == EXIT_CANCELLED:
            raise CancelledError("The installation was cancelled.")
        if result.error or result.exit not in (EXIT_SUCCESS,):
            code, details = result.error or (0, f"exit code {result.exit}")
            raise PorchError(explain_pk_error(details), details)
        return result

    def install_file(self, path: str, progress: ProgressFn | None = None, cancellable=None) -> None:
        self._run("InstallFiles", "tas", (FLAG_NONE, [path]), progress, cancellable)

    def resolve_installed(self, name: str) -> str | None:
        result = self._run("Resolve", "tas", (FILTER_INSTALLED, [name]))
        for _info, package_id, _summary in result.packages:
            if package_id.split(";")[0] == name:
                return package_id
        return None

    def remove_package(
        self, name: str, progress: ProgressFn | None = None, cancellable=None
    ) -> None:
        package_id = self.resolve_installed(name)
        if package_id is None:
            raise PorchError(f"“{name}” isn't installed.")
        self._run(
            "RemovePackages", "tasbb", (FLAG_NONE, [package_id], False, True), progress, cancellable
        )


def explain_pk_error(details: str) -> str:
    lower = details.lower()
    if "depend" in lower or "unmet" in lower or "broken" in lower:
        return (
            "This package needs other software that isn't available on this system, "
            "so it can't be installed."
        )
    if "architecture" in lower:
        return "This package is for a different kind of computer."
    if "space" in lower:
        return "There isn't enough free disk space."
    if "lock" in lower:
        return (
            "Another program is installing or updating software right now. Wait for it "
            "to finish and try again."
        )
    if "not authorized" in lower or "authoriz" in lower:
        return "You didn't give permission, so nothing was changed."
    return "The system package manager couldn't finish."


class DebInstaller:
    """``.deb`` packages via PackageKit, recorded in the Porch registry."""

    def __init__(self, client: PackageKitClient | None = None, registry: Registry | None = None):
        self.client = client or PackageKitClient()
        self.registry = registry or Registry()

    def installed(self, package: str) -> RegistryEntry | None:
        entry = self.registry.get(package)
        return entry if entry and entry.kind == "deb" else None

    def install(self, pkg, progress: ProgressFn | None = None, cancellable=None) -> RegistryEntry:
        self.client.install_file(pkg.path, progress, cancellable)
        entry = RegistryEntry(
            app_id=pkg.package,
            kind="deb",
            name=pkg.package,
            version=pkg.version,
            path=pkg.package,
            installed_size=pkg.installed_size,
            extra={"architecture": pkg.architecture, "summary": pkg.summary},
        )
        self.registry.add(entry)
        return entry

    def uninstall(
        self, package: str, progress: ProgressFn | None = None, cancellable=None
    ) -> RegistryEntry | None:
        self.client.remove_package(package, progress, cancellable)
        return self.registry.remove(package)
