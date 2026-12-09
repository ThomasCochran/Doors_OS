# SPDX-License-Identifier: GPL-3.0-or-later
"""Installing and removing Flatpak apps with ``Flatpak.Transaction``.

Porch never shells out to the ``flatpak`` command for this. Everything the
GUI shows (plan, progress, questions, errors) comes through the callbacks in
:class:`Callbacks`, which are called on the thread that runs the transaction.
"""

from __future__ import annotations

import contextlib
import os
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from porch.core.errors import CancelledError, PorchError, from_glib
from porch.core.flatpak_backend import load_flatpak
from porch.core.flatpakref import FlatpakRef
from porch.core.log import get_logger
from porch.core.shortcuts import remove_desktop_shortcut

log = get_logger("installer")

USER, SYSTEM = "user", "system"


@dataclass(frozen=True)
class PlannedOp:
    action: str  # "install", "update", "uninstall", "install-bundle"
    ref: str  # e.g. "runtime/org.gnome.Platform/x86_64/49"
    remote: str = ""
    download_size: int = 0
    installed_size: int = 0

    @property
    def name(self) -> str:
        parts = self.ref.split("/")
        return parts[1] if len(parts) > 1 else self.ref

    @property
    def is_runtime(self) -> bool:
        return self.ref.startswith("runtime/")


@dataclass
class InstallPlan:
    ops: list[PlannedOp] = field(default_factory=list)

    @property
    def download_size(self) -> int:
        return sum(op.download_size for op in self.ops)

    @property
    def installed_size(self) -> int:
        return sum(op.installed_size for op in self.ops)

    @property
    def runtimes(self) -> list[PlannedOp]:
        return [op for op in self.ops if op.is_runtime and op.action != "uninstall"]

    @property
    def apps(self) -> list[PlannedOp]:
        return [op for op in self.ops if not op.is_runtime]


@dataclass(frozen=True)
class RemoteRequest:
    """libflatpak wants to add a new source (remote) to the installation."""

    name: str
    url: str
    for_runtime: bool  # True: needed for the app's runtime; False: the app's own source
    from_id: str = ""


@dataclass(frozen=True)
class ProgressInfo:
    fraction: float  # 0.0 – 1.0 for the whole transaction
    status: str  # plain-language, e.g. "Downloading Calculator (2 of 3)"
    detail: str = ""  # libflatpak's own status text
    op_index: int = 0
    op_count: int = 0


@dataclass
class Callbacks:
    confirm_remote: Callable[[RemoteRequest], bool] | None = None  # default: say no
    confirm_plan: Callable[[InstallPlan], bool] | None = None  # default: go ahead
    progress: Callable[[ProgressInfo], None] | None = None
    warning: Callable[[str], None] | None = None


@dataclass
class InstallState:
    installed: bool
    version: str = ""
    branch: str = ""
    origin: str = ""
    commit: str = ""
    update_available: bool | None = None  # None = couldn't check


STATUS_VERBS = {
    "install": "Installing",
    "install-bundle": "Installing",
    "update": "Updating",
    "uninstall": "Removing",
}


def progress_info(
    plan: InstallPlan, index: int, done_bytes: int, fraction_in_op: float, detail: str
) -> ProgressInfo:
    """Overall progress, weighted by download size when libflatpak reports one."""
    op = plan.ops[index]
    total = plan.download_size
    if total > 0:
        fraction = (done_bytes + fraction_in_op * op.download_size) / total
    else:
        fraction = (index + fraction_in_op) / len(plan.ops)
    status = f"{STATUS_VERBS.get(op.action, 'Working on')} {op.name}"
    if len(plan.ops) > 1:
        status = f"{status} ({index + 1} of {len(plan.ops)})"
    return ProgressInfo(
        fraction=max(0.0, min(1.0, fraction)),
        status=status,
        detail=detail,
        op_index=index,
        op_count=len(plan.ops),
    )


class _TransactionRun:
    """Answers libflatpak's signals for one transaction and remembers what happened."""

    def __init__(self, installer: FlatpakInstaller, callbacks: Callbacks, cancellable):
        self.installer = installer
        self.callbacks = callbacks
        self.cancellable = cancellable
        self.plan = InstallPlan()
        self.index = 0  # the operation running now
        self.done_bytes = 0  # downloaded by the operations before it
        self.refused: RemoteRequest | None = None  # a source the person said no to
        self.error = None  # GLib.Error from a failed operation
        self.porch_error: PorchError | None = None  # our own check failed (e.g. disk space)

    def connect(self, transaction) -> None:
        transaction.connect("add-new-remote", self.on_add_new_remote)
        transaction.connect("ready", self.on_ready)
        transaction.connect("new-operation", self.on_new_operation)
        transaction.connect("operation-error", self.on_operation_error)
        transaction.connect("end-of-lifed-with-rebase", self.on_eol)
        transaction.connect("choose-remote-for-ref", lambda *_args: 0)

    def on_add_new_remote(self, _t, reason, from_id, name, url) -> bool:
        Flatpak, _, _ = load_flatpak()
        request = RemoteRequest(
            name=name,
            url=url,
            from_id=from_id or "",
            for_runtime=reason == Flatpak.TransactionRemoteReason.RUNTIME_DEPS,
        )
        confirm = self.callbacks.confirm_remote
        allowed = bool(confirm and confirm(request))
        if not allowed:
            # libflatpak would quietly fall back to a hidden "origin" source;
            # "no" must mean no, so remember it and abort in on_ready.
            self.refused = request
        return allowed

    def on_ready(self, transaction) -> bool:
        from porch.core.preflight import NotEnoughSpaceError, check_disk_space

        if self.refused is not None:
            return False
        self.plan.ops += [
            PlannedOp(
                action=op.get_operation_type().value_nick,
                ref=op.get_ref(),
                remote=op.get_remote() or "",
                download_size=op.get_download_size(),
                installed_size=op.get_installed_size(),
            )
            for op in transaction.get_operations()
        ]
        log.debug("plan: %s", self.plan.ops)
        needed = sum(op.installed_size for op in self.plan.ops if op.action != "uninstall")
        if needed:
            try:
                check_disk_space(needed, self.installer.installation_path())
            except NotEnoughSpaceError as exc:
                self.porch_error = exc
                return False
        confirm = self.callbacks.confirm_plan
        return True if confirm is None else bool(confirm(self.plan))

    def report(self, fraction_in_op: float, detail: str) -> None:
        if self.callbacks.progress and self.plan.ops:
            index = min(self.index, len(self.plan.ops) - 1)
            self.callbacks.progress(
                progress_info(self.plan, index, self.done_bytes, fraction_in_op, detail)
            )

    def on_new_operation(self, _t, op, progress) -> None:
        # Operations run in order, so a new one means the previous ones are done.
        refs = [p.ref for p in self.plan.ops]
        if op.get_ref() in refs:
            self.index = refs.index(op.get_ref())
            self.done_bytes = sum(p.download_size for p in self.plan.ops[: self.index])
        progress.set_update_frequency(200)
        progress.connect(
            "changed", lambda p: self.report(p.get_progress() / 100.0, p.get_status() or "")
        )
        self.report(0.0, "")

    def on_operation_error(self, _t, op, error, details) -> bool:
        Flatpak, _, _ = load_flatpak()
        if not details & Flatpak.TransactionErrorDetails.NON_FATAL:
            self.error = error
            return False
        if self.callbacks.warning:
            self.callbacks.warning(
                f"An optional part ({op.get_ref()}) couldn't be installed: {error.message}"
            )
        return True

    def on_eol(self, _t, ref, reason, *_rest) -> bool:
        if self.callbacks.warning:
            self.callbacks.warning(f"{ref} is no longer supported by its developers: {reason}")
        return False  # never switch to a replacement without asking

    def explain_failure(self, exc) -> PorchError:
        """The plain-language error for a transaction that stopped."""
        if self.porch_error is not None:
            return self.porch_error
        if self.refused is not None:
            return CancelledError(
                f"The source “{self.refused.name}” wasn't added, so the app can't be installed.",
                str(exc.message),
            )
        err = from_glib(self.error or exc)
        declined_plan = (
            self.callbacks.confirm_plan is not None
            and self.plan.ops
            and not (self.cancellable and self.cancellable.is_cancelled())
        )
        if isinstance(err, CancelledError) and declined_plan:
            return CancelledError("You chose not to continue.", err.details)
        return err


class FlatpakInstaller:
    """Installs into one Flatpak installation: the user's, the system's, or a folder."""

    def __init__(self, scope: str | None = None, path: str | os.PathLike | None = None):
        if path is None and os.environ.get("PORCH_INSTALLATION"):
            path = os.environ["PORCH_INSTALLATION"]
        if scope is None:
            from porch.core.config import load_settings

            scope = load_settings().install_scope
        self.scope = scope
        self.path = Path(path) if path else None
        self._installation = None

    @property
    def label(self) -> str:
        if self.path:
            return f"in {self.path}"
        return "just for you" if self.scope == USER else "for everyone on this computer"

    @property
    def scope_key(self) -> str:
        """``"user"``, ``"system"`` or ``"path"`` (a custom installation folder)."""
        return "path" if self.path else self.scope

    @property
    def installation(self):
        if self._installation is None:
            Flatpak, GLib, Gio = load_flatpak()
            try:
                if self.path:
                    self.path.mkdir(parents=True, exist_ok=True)
                    self._installation = Flatpak.Installation.new_for_path(
                        Gio.File.new_for_path(str(self.path)), True, None
                    )
                elif self.scope == SYSTEM:
                    self._installation = Flatpak.Installation.new_system(None)
                else:
                    self._installation = Flatpak.Installation.new_user(None)
            except GLib.Error as exc:
                raise from_glib(exc) from exc
        return self._installation

    def installation_path(self) -> Path:
        if self.path:
            return self.path
        _, GLib, _ = load_flatpak()
        try:
            return Path(self.installation.get_path().get_path())
        except GLib.Error:
            return Path.home()

    # --- looking --------------------------------------------------------

    def find_installed(self, name: str, branch: str | None = None):
        """Installed refs called ``name`` (apps first)."""
        _, GLib, _ = load_flatpak()
        try:
            refs = self.installation.list_installed_refs(None)
        except GLib.Error as exc:
            raise from_glib(exc) from exc
        found = [
            r for r in refs if r.get_name() == name and (not branch or r.get_branch() == branch)
        ]
        found.sort(key=lambda r: (r.format_ref().startswith("runtime/"), r.get_branch()))
        return found

    def state(self, ref: FlatpakRef, check_updates: bool = True) -> InstallState:
        Flatpak, GLib, _ = load_flatpak()
        kind = Flatpak.RefKind.RUNTIME if ref.is_runtime else Flatpak.RefKind.APP
        try:
            installed = self.installation.get_installed_ref(
                kind, ref.name, ref.arch, ref.branch, None
            )
        except GLib.Error:
            return InstallState(installed=False)
        state = InstallState(
            installed=True,
            version=installed.get_appdata_version() or "",
            branch=installed.get_branch(),
            origin=installed.get_origin() or "",
            commit=installed.get_commit() or "",
        )
        if check_updates and state.origin:
            try:
                remote_ref = self.installation.fetch_remote_ref_sync(
                    state.origin, kind, ref.name, ref.arch, ref.branch, None
                )
                state.update_available = remote_ref.get_commit() != state.commit
            except GLib.Error:
                state.update_available = None
        return state

    # --- doing ----------------------------------------------------------

    def _new_transaction(self):
        Flatpak, GLib, _ = load_flatpak()
        try:
            transaction = Flatpak.Transaction.new_for_installation(self.installation, None)
        except GLib.Error as exc:
            raise from_glib(exc) from exc
        # Let user installs reuse runtimes that are already installed system-wide.
        transaction.add_default_dependency_sources()
        return transaction

    def install(
        self, source, callbacks: Callbacks | None = None, cancellable=None, reinstall: bool = False
    ) -> InstallPlan:
        """Install from a :class:`FlatpakRef` or a :class:`FlatpakBundle`.

        ``reinstall`` replaces an installed copy (used to update from a newer bundle).
        """
        _, GLib, Gio = load_flatpak()
        log.info(
            "install %s (%s) %s",
            source.ref_string,
            "bundle" if source.is_bundle else "flatpakref",
            self.label,
        )
        transaction = self._new_transaction()
        transaction.set_reinstall(reinstall)
        try:
            if source.is_bundle:
                transaction.add_install_bundle(Gio.File.new_for_path(source.path), None)
            else:
                transaction.add_install_flatpakref(GLib.Bytes.new(source.raw))
        except GLib.Error as exc:
            raise from_glib(exc) from exc
        return self._run(transaction, callbacks or Callbacks(), cancellable)

    def update(
        self, ref: FlatpakRef, callbacks: Callbacks | None = None, cancellable=None
    ) -> InstallPlan:
        _, GLib, _ = load_flatpak()
        log.info("update %s %s", ref.ref_string, self.label)
        transaction = self._new_transaction()
        try:
            transaction.add_update(ref.ref_string, None, None)
        except GLib.Error as exc:
            raise from_glib(exc) from exc
        return self._run(transaction, callbacks or Callbacks(), cancellable)

    def remove(
        self,
        name: str,
        callbacks: Callbacks | None = None,
        cancellable=None,
        branch: str | None = None,
    ) -> InstallPlan:
        _, GLib, _ = load_flatpak()
        found = self.find_installed(name, branch)
        if not found:
            raise PorchError(f"“{name}” isn't installed ({self.label}).")
        apps = [r for r in found if r.format_ref().startswith("app/")] or found
        if len({r.get_branch() for r in apps}) > 1:
            branches = ", ".join(sorted({r.get_branch() for r in apps}))
            raise PorchError(
                f"More than one version of “{name}” is installed. Choose one with --branch.",
                f"branches: {branches}",
            )
        plan = self.remove_refs([apps[0].format_ref()], callbacks, cancellable)
        remove_desktop_shortcut(f"{name}.desktop", f"X-Flatpak={name}")
        return plan

    def remove_refs(
        self, refs: list[str], callbacks: Callbacks | None = None, cancellable=None
    ) -> InstallPlan:
        """Remove installed refs (e.g. ``"runtime/org.gnome.Platform/x86_64/49"``) in one go."""
        _, GLib, _ = load_flatpak()
        log.info("remove %s %s", ", ".join(refs), self.label)
        transaction = self._new_transaction()
        try:
            for ref in refs:
                transaction.add_uninstall(ref)
        except GLib.Error as exc:
            raise from_glib(exc) from exc
        return self._run(transaction, callbacks or Callbacks(), cancellable)

    def _run(self, transaction, callbacks: Callbacks, cancellable) -> InstallPlan:
        _, GLib, _ = load_flatpak()
        run = _TransactionRun(self, callbacks, cancellable)
        run.connect(transaction)
        remotes_before = self._remote_names()
        try:
            with warnings.catch_warnings():
                # PyGObject warns about libflatpak's signal argument types; harmless.
                warnings.filterwarnings("ignore", message=".*assertion.*")
                transaction.run(cancellable)
        except GLib.Error as exc:
            log.warning("transaction failed: %s", exc.message)
            self._forget_unused_remotes(self._remote_names() - remotes_before)
            raise run.explain_failure(exc) from exc
        run.report(1.0, "")
        log.info("transaction finished: %d operation(s)", len(run.plan.ops))
        return run.plan

    def _remote_names(self) -> set[str]:
        _, GLib, _ = load_flatpak()
        try:
            return {r.get_name() for r in self.installation.list_remotes(None)}
        except GLib.Error:
            return set()

    def _forget_unused_remotes(self, names: set[str]) -> None:
        """Undo sources added by a transaction that then failed or was cancelled."""
        _, GLib, _ = load_flatpak()
        if not names:
            return
        try:
            used = {r.get_origin() for r in self.installation.list_installed_refs(None)}
            for name in names:
                if name not in used:
                    self.installation.remove_remote(name, None)
        except GLib.Error:
            pass  # best effort: a leftover source is harmless


# --- helpers used by the wizard ----------------------------------------------


def installed_refs_visible_to(target: FlatpakInstaller) -> set[str]:
    """Refs already installed where ``target`` can use them as dependencies."""
    Flatpak, GLib, _ = load_flatpak()
    installations = [target.installation]
    if target.path is None and target.scope == USER:
        with contextlib.suppress(GLib.Error):
            installations.extend(Flatpak.get_system_installations(None))
    refs: set[str] = set()
    for installation in installations:
        try:
            refs.update(r.format_ref() for r in installation.list_installed_refs(None))
        except GLib.Error:
            continue
    return refs


def estimate_install_plan(
    ref: FlatpakRef, target: FlatpakInstaller, peek_path: str | os.PathLike | None = None
) -> InstallPlan:
    """Work out what installing ``ref`` would download, without changing anything.

    The dry run happens in Porch's private peek installation (so no source is
    added to the real one); then everything that's already installed where the
    target can reuse it is left out.
    """
    from porch.core.paths import peek_installation_dir

    peek = FlatpakInstaller(path=peek_path or peek_installation_dir())
    captured: list[InstallPlan] = []

    def confirm_plan(plan: InstallPlan) -> bool:
        captured.append(plan)
        return False

    with contextlib.suppress(CancelledError):
        peek.install(ref, Callbacks(confirm_remote=lambda _r: True, confirm_plan=confirm_plan))
    if not captured:
        raise PorchError("Porch couldn't work out what needs to be downloaded.")
    already = installed_refs_visible_to(target)
    return InstallPlan(ops=[op for op in captured[0].ops if op.ref not in already])


def launch(app_id: str, installer: FlatpakInstaller | None = None) -> None:
    """Start an installed app."""
    _, GLib, _ = load_flatpak()
    installer = installer or FlatpakInstaller()
    found = [r for r in installer.find_installed(app_id) if r.format_ref().startswith("app/")]
    if not found:
        raise PorchError(f"“{app_id}” isn't installed, so it can't be started.")
    try:
        installer.installation.launch(app_id, None, found[0].get_branch(), None, None)
    except GLib.Error as exc:
        raise PorchError("The app couldn't be started.", str(exc.message)) from exc


def exported_desktop_file(app_id: str, installer: FlatpakInstaller) -> Path | None:
    """The .desktop file Flatpak exported for ``app_id``, if any."""
    _, GLib, _ = load_flatpak()
    try:
        base = Path(installer.installation.get_path().get_path())
    except GLib.Error:
        return None
    path = base / "exports" / "share" / "applications" / f"{app_id}.desktop"
    return path if path.exists() else None
