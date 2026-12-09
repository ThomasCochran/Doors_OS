# SPDX-License-Identifier: GPL-3.0-or-later
"""Everything that talks to libflatpak lives here.

PyGObject is imported lazily so the rest of ``porch.core`` (the file
readers and the permission wording) works and can be tested on machines without the bindings.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from porch.core.errors import MetadataUnavailableError, PorchError
from porch.core.flatpakref import FlatpakRef
from porch.core.paths import peek_installation_dir


def load_flatpak():
    """Return the ``Flatpak`` and ``GLib``/``Gio`` modules, or raise PorchError."""
    try:
        import gi

        gi.require_version("Flatpak", "1.0")
        from gi.repository import Flatpak, Gio, GLib
    except (ImportError, ValueError) as exc:
        raise PorchError(
            "Flatpak support isn't available on this computer.",
            f"Could not load the Flatpak GObject bindings: {exc}. "
            "Install PyGObject and the Flatpak typelib (gir1.2-flatpak-1.0).",
        ) from exc
    return Flatpak, GLib, Gio


@dataclass
class RemoteRefInfo:
    download_size: int = 0
    installed_size: int = 0
    eol: str = ""
    eol_rebase: str = ""
    commit: str = ""


def describe_glib_error(exc: Exception) -> str:
    domain = getattr(exc, "domain", "")
    code = getattr(exc, "code", "")
    message = getattr(exc, "message", str(exc))
    return f"{domain}:{code}: {message}" if domain else str(exc)


class PeekInstallation:
    """A private Flatpak installation used to read details about remote apps.

    It lives in Porch's cache folder, so adding a remote to it never changes
    which remotes the user's real installation trusts.
    """

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else peek_installation_dir()
        self._installation = None

    @property
    def installation(self):
        if self._installation is None:
            Flatpak, GLib, Gio = load_flatpak()
            self.path.mkdir(parents=True, exist_ok=True)
            try:
                self._installation = Flatpak.Installation.new_for_path(
                    Gio.File.new_for_path(str(self.path)), True, None
                )
            except GLib.Error as exc:
                raise PorchError(
                    "Porch couldn't prepare its private workspace.", describe_glib_error(exc)
                ) from exc
        return self._installation

    @staticmethod
    def remote_name_for(url: str) -> str:
        return "peek-" + hashlib.sha1(url.encode()).hexdigest()[:12]

    def ensure_remote(self, ref: FlatpakRef) -> str:
        """Add (or refresh) a temporary remote for the repository ``ref`` points at."""
        Flatpak, GLib, _ = load_flatpak()
        name = self.remote_name_for(ref.url)
        lines = ["[Flatpak Repo]", f"Url={ref.url}"]
        if ref.gpg_key:
            lines.append(f"GPGKey={ref.gpg_key}")
        if ref.collection_id:
            lines.append(f"DeployCollectionID={ref.collection_id}")
        try:
            remote = Flatpak.Remote.new_from_file(
                name, GLib.Bytes.new("\n".join(lines).encode() + b"\n")
            )
            if not ref.gpg_key:
                remote.set_gpg_verify(False)
            self.installation.add_remote(remote, True, None)
        except GLib.Error as exc:
            raise PorchError(
                "Porch couldn't connect to the app's source.", describe_glib_error(exc)
            ) from exc
        return name

    def _ref(self, ref: FlatpakRef):
        Flatpak, _, _ = load_flatpak()
        return Flatpak.Ref.parse(ref.ref_string)

    def fetch_metadata(self, ref: FlatpakRef) -> bytes:
        """Download the app's ``metadata`` file (its permissions and runtime)."""
        _, GLib, _ = load_flatpak()
        remote = self.ensure_remote(ref)
        try:
            data = self.installation.fetch_remote_metadata_sync(remote, self._ref(ref), None)
        except GLib.Error as exc:
            raise MetadataUnavailableError(
                "Porch couldn't download this app's details. Check your internet connection.",
                describe_glib_error(exc),
            ) from exc
        return bytes(data.get_data())

    def fetch_ref_info(self, ref: FlatpakRef) -> RemoteRefInfo:
        Flatpak, GLib, _ = load_flatpak()
        remote = self.ensure_remote(ref)
        kind = Flatpak.RefKind.RUNTIME if ref.is_runtime else Flatpak.RefKind.APP
        try:
            rref = self.installation.fetch_remote_ref_sync(
                remote, kind, ref.name, ref.arch, ref.branch, None
            )
        except GLib.Error as exc:
            raise MetadataUnavailableError(
                "Porch couldn't find this app in its source.", describe_glib_error(exc)
            ) from exc
        return RemoteRefInfo(
            download_size=rref.get_download_size(),
            installed_size=rref.get_installed_size(),
            eol=rref.get_eol() or "",
            eol_rebase=rref.get_eol_rebase() or "",
            commit=rref.get_commit() or "",
        )

    def fetch_runtime_info(self, ref: FlatpakRef, runtime: str) -> RemoteRefInfo | None:
        """Look up the app's runtime (``id/arch/branch``) in the same source."""
        Flatpak, GLib, _ = load_flatpak()
        parts = runtime.split("/")
        if len(parts) != 3:
            return None
        remote = self.ensure_remote(ref)
        try:
            rref = self.installation.fetch_remote_ref_sync(
                remote, Flatpak.RefKind.RUNTIME, parts[0], parts[1], parts[2], None
            )
        except GLib.Error:
            return None  # e.g. the runtime lives in a different repository
        return RemoteRefInfo(
            download_size=rref.get_download_size(),
            installed_size=rref.get_installed_size(),
            eol=rref.get_eol() or "",
            eol_rebase=rref.get_eol_rebase() or "",
        )

    def appstream_file(self, ref: FlatpakRef) -> Path | None:
        """Download the remote's AppStream catalog and return its path."""
        _, GLib, _ = load_flatpak()
        remote = self.ensure_remote(ref)
        try:
            self.installation.update_appstream_full_sync(remote, ref.arch, None, None)
            remote_obj = self.installation.get_remote_by_name(remote, None)
        except GLib.Error:
            return None
        folder = Path(remote_obj.get_appstream_dir(ref.arch).get_path())
        for name in ("appstream.xml.gz", "appstream.xml"):
            if (folder / name).exists():
                return folder / name
        return None
