# SPDX-License-Identifier: GPL-3.0-or-later
"""Put together everything Porch knows about an app file, before installing it."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from porch.core.appstream import (
    AppDetails,
    FlathubClient,
    details_from_appstream_xml,
    load_appstream_file,
)
from porch.core.detect import load_source
from porch.core.errors import PorchError
from porch.core.flatpak_backend import PeekInstallation, RemoteRefInfo
from porch.core.flatpakref import FlatpakRef
from porch.core.metadata import AppMetadata, parse_metadata
from porch.core.permissions import Permission, PermissionSet, translate


@dataclass
class AppReport:
    ref: FlatpakRef
    details: AppDetails
    metadata: AppMetadata | None = None
    ref_info: RemoteRefInfo | None = None
    permission_set: PermissionSet | None = None
    runtime_info: RemoteRefInfo | None = None
    icon_data: bytes = b""
    warnings: list[str] = field(default_factory=list)

    @property
    def permissions(self) -> list[Permission] | None:
        """Translated permissions, or ``None`` when we couldn't find out."""
        if self.permission_set is None:
            return None
        return translate(self.permission_set, self.app_id)

    @property
    def app_id(self) -> str:
        return getattr(self.ref, "app_id", "") or self.ref.name

    @property
    def display_name(self) -> str:
        return self.details.name or self.ref.title.removesuffix(" from flathub") or self.ref.name

    @property
    def source(self) -> str:
        return self.ref.source_label

    @property
    def eol_warnings(self) -> list[str]:
        """End-of-life notices, in plain language."""
        out = []
        if (self.ref_info and self.ref_info.eol) or self.details.is_eol:
            reason = self.ref_info.eol if self.ref_info and self.ref_info.eol else ""
            out.append(
                f"This app is no longer looked after by its developers: {reason}"
                if reason
                else "This app is no longer looked after by its developers."
            )
        if self.runtime_info and self.runtime_info.eol:
            runtime = self.metadata.runtime_id if self.metadata else "its runtime"
            out.append(
                f"This app is built on {runtime}, which no longer gets security updates. "
                "It may still work, but it's less safe."
            )
        return out

    @property
    def is_bundle(self) -> bool:
        return self.ref.is_bundle

    @property
    def is_appimage(self) -> bool:
        return self.ref.is_appimage

    @property
    def is_windows(self) -> bool:
        return self.ref.is_windows

    @property
    def is_deb(self) -> bool:
        return self.ref.is_deb

    @property
    def unsigned_bundle(self) -> bool:
        return self.ref.is_bundle and not self.ref.signed


def inspect_appimage(info) -> AppReport:
    """AppImages carry their own details; they have no Flatpak permissions."""
    details = info.details or AppDetails(app_id=info.app_id)
    details.app_id = info.app_id
    details.name = info.name or details.name
    details.version = info.version or details.version
    details.summary = details.summary or info.comment
    details.verified = False
    report = AppReport(ref=info, details=details)
    report.ref_info = RemoteRefInfo(download_size=0, installed_size=info.size)
    report.icon_data = info.icon
    return report


def inspect_windows(program) -> AppReport:
    details = AppDetails(
        app_id=program.app_id,
        name=program.name,
        developer=program.company,
        version=program.version,
        summary="A Windows program",
    )
    report = AppReport(ref=program, details=details)
    report.ref_info = RemoteRefInfo(download_size=0, installed_size=program.size)
    return report


def inspect_deb(pkg) -> AppReport:
    """Debian packages: details from the control file; no sandbox, no permissions."""
    from porch.core.deb import owner_from_maintainer

    details = AppDetails(
        app_id=pkg.package,
        name=pkg.package,
        summary=pkg.summary,
        description=pkg.description,
        developer=owner_from_maintainer(pkg.maintainer),
        version=pkg.version,
        homepage=pkg.homepage,
    )
    report = AppReport(ref=pkg, details=details)
    report.ref_info = RemoteRefInfo(download_size=0, installed_size=pkg.installed_size)
    return report


def inspect_bundle(bundle) -> AppReport:
    """Everything is inside the file: no network needed."""
    report = AppReport(ref=bundle, details=AppDetails(app_id=bundle.name))
    if bundle.appstream:
        try:
            found = details_from_appstream_xml(bundle.appstream, bundle.name)
        except Exception:  # noqa: BLE001 - bad appstream is not fatal
            found = None
        if found:
            found.verified = False  # a file can't prove who made it
            report.details = found
    if bundle.metadata:
        try:
            report.metadata = parse_metadata(bundle.metadata)
            report.permission_set = PermissionSet.from_metadata(report.metadata)
        except PorchError as exc:
            report.warnings.append(exc.message)
    report.ref_info = RemoteRefInfo(download_size=0, installed_size=bundle.installed_size)
    report.icon_data = bundle.icon
    return report


def inspect_ref(
    ref: FlatpakRef,
    *,
    online: bool = True,
    flathub: FlathubClient | None = None,
    peek: PeekInstallation | None = None,
) -> AppReport:
    """Collect details for ``ref``. Network problems become warnings, not crashes."""
    if ref.is_windows:
        return inspect_windows(ref)
    if ref.is_deb:
        return inspect_deb(ref)
    if ref.is_appimage:
        return inspect_appimage(ref)
    if ref.is_bundle:
        return inspect_bundle(ref)
    report = AppReport(ref=ref, details=AppDetails(app_id=ref.name, homepage=ref.homepage))
    if not online:
        report.warnings.append("Offline mode: showing only what's inside the file.")
        return report

    flathub = flathub or FlathubClient()
    peek = peek or PeekInstallation()
    if ref.is_flathub:
        report.details = _attempt(report, flathub.details, ref.name) or report.details
    _attempt(report, _read_metadata, report, peek)
    if report.permission_set is None and ref.is_flathub:
        # Fallback: Flathub's API publishes the same permissions as JSON.
        report.permission_set = _flathub_permissions(flathub, ref.name)
    if not report.details.name and not ref.is_flathub:
        report.details = _attempt(report, _remote_appstream, peek, ref) or report.details
    if not report.details.homepage:
        report.details.homepage = ref.homepage
    return report


def _attempt(report: AppReport, func, *args):
    """``func(*args)``, turning a :class:`PorchError` into a warning on ``report``."""
    try:
        return func(*args)
    except PorchError as exc:
        report.warnings.append(exc.message)
        return None


def _read_metadata(report: AppReport, peek: PeekInstallation) -> None:
    """Permissions, sizes and the runtime's end-of-life status, from the app's remote."""
    ref = report.ref
    report.metadata = parse_metadata(peek.fetch_metadata(ref))
    report.permission_set = PermissionSet.from_metadata(report.metadata)
    report.ref_info = peek.fetch_ref_info(ref)
    if report.metadata.runtime:
        report.runtime_info = peek.fetch_runtime_info(ref, report.metadata.runtime)


def _flathub_permissions(flathub: FlathubClient, app_id: str) -> PermissionSet | None:
    try:
        perms = (flathub.summary(app_id).get("metadata") or {}).get("permissions")
    except PorchError:
        return None
    return PermissionSet.from_flathub_json(perms) if perms is not None else None


def _remote_appstream(peek: PeekInstallation, ref: FlatpakRef) -> AppDetails | None:
    """App details from a non-Flathub remote's AppStream catalog."""
    path = peek.appstream_file(ref)
    return load_appstream_file(path, ref.name) if path else None


def inspect_file(path: str | Path, **kwargs) -> AppReport:
    return inspect_ref(load_source(path), **kwargs)
