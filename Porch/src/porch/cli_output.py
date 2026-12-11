# SPDX-License-Identifier: GPL-3.0-or-later
"""How the command line talks to people: reports, plans, progress bars, questions."""

from __future__ import annotations

import sys
import textwrap
from shlex import quote

from porch.core.download import flathub_ref_url
from porch.core.inspect import AppReport
from porch.core.installer import InstallPlan, ProgressInfo
from porch.core.permissions import Permission, Risk, grouped, overall_risk, summary_line
from porch.core.units import format_size, plural

RISK_MARK = {Risk.LOW: "  ", Risk.MEDIUM: "! ", Risk.HIGH: "!!"}

APPIMAGE_NOTICE = (
    "⚠ AppImages are NOT sandboxed: once started, this app can do anything you can,\n"
    "  including reading and changing all your files. Only install it if you trust\n"
    "  where it came from."
)

DEB_NOTICE = (
    "⚠ Debian packages install with full administrator (root) access. Their files can go\n"
    "  anywhere on the system and their setup scripts run as root. Only install packages\n"
    "  from sources you trust."
)


# --- questions and progress ------------------------------------------------------


def ask(question: str, default: bool, assume_yes: bool = False) -> bool:
    """Ask a yes/no question. Without a terminal, take the safe default."""
    if assume_yes:
        print(f"{question} yes")
        return True
    if not sys.stdin.isatty():
        answer = "yes" if default else "no"
        print(f"{question} {answer} (not asked: no terminal)")
        return default
    hint = "[Y/n]" if default else "[y/N]"
    try:
        answer = input(f"{question} {hint} ").strip().lower()
    except EOFError:
        return default
    return default if not answer else answer in ("y", "yes")


class ProgressPrinter:
    """A one-line progress bar that redraws itself in place."""

    def __init__(self, stream=None):
        self.stream = stream or sys.stdout
        self.last = ""

    def __call__(self, info: ProgressInfo) -> None:
        width = 24
        filled = int(info.fraction * width)
        line = (
            f"  [{'#' * filled}{'-' * (width - filled)}] {info.fraction * 100:3.0f}%  {info.status}"
        )
        if line != self.last:
            pad = max(0, len(self.last) - len(line))
            self.stream.write("\r" + line + " " * pad)
            self.stream.flush()
            self.last = line

    def simple(self, fraction: float, text: str) -> None:
        """For the AppImage and .deb installers, which report (fraction, text)."""
        self(ProgressInfo(fraction, text))

    def finish(self) -> None:
        if self.last:
            self.stream.write("\n")
            self.last = ""


# --- reports ---------------------------------------------------------------------


def _field(label: str, value: str) -> str:
    return f"  {label + ':':<12} {value}" if value else ""


def render_permissions(permissions: list[Permission] | None) -> list[str]:
    lines = ["", "What this app can access"]
    if permissions is None:
        lines.append("  Porch couldn't find out what this app can access.")
        return lines
    lines.append(f"  {summary_line(permissions)}")
    lines.append(f"  Overall risk: {overall_risk(permissions).label}")
    for category, items in grouped(permissions):
        lines += ["", f"  {category.label}"]
        lines += [f"   {RISK_MARK[p.risk]} {p.text}" for p in items]
    return lines


def render_report(report: AppReport) -> str:
    """Everything ``porch inspect`` shows about an app file."""
    d = report.details
    lines = [report.display_name]
    if d.summary:
        lines.append(d.summary)
    lines.append("")
    rows = [
        _field("App ID", report.app_id),
        _field("Version", d.version),
        _field("Branch", report.ref.branch),
        _field("Developer", d.developer + ("  ✔ verified" if d.verified else "")),
        _field("Source", report.source),
        _field("Homepage", d.homepage),
        _field("License", d.license),
    ]
    if report.metadata and report.metadata.runtime:
        rows.append(_field("Runtime", report.metadata.runtime))
    if report.ref_info:
        rows.append(_field("Download", format_size(report.ref_info.download_size)))
        rows.append(_field("Installed", format_size(report.ref_info.installed_size)))
    lines.extend(row for row in rows if row)
    if d.description:
        lines.append("")
        lines += [
            textwrap.fill(para, width=78, initial_indent="  ", subsequent_indent="  ")
            if para
            else ""
            for para in d.description.split("\n")
        ]
    if report.eol_warnings:
        lines.append("")
        lines.extend(f"⚠ {w}" for w in report.eol_warnings)
    if report.is_windows:
        lines += ["", render_windows_help(report.ref)]
    elif report.is_appimage:
        lines += [
            "",
            "What this app can access",
            "  Everything you can: AppImages are not sandboxed.",
        ]
    else:
        lines.extend(render_permissions(report.permissions))
    if report.warnings:
        lines.append("")
        lines.extend(f"⚠ {w}" for w in report.warnings)
    return "\n".join(lines)


def report_to_dict(report: AppReport) -> dict:
    """``porch inspect --json``. The keys are a stable interface: don't rename them."""
    d = report.details
    out = {
        "app_id": report.app_id,
        "name": report.display_name,
        "summary": d.summary,
        "version": d.version,
        "branch": report.ref.branch,
        "developer": d.developer,
        "verified": d.verified,
        "source": report.source,
        "homepage": d.homepage,
        "license": d.license,
        "description": d.description,
        "warnings": report.warnings,
        "end_of_life": report.eol_warnings,
    }
    perms = report.permissions
    if perms is not None:
        out["permissions"] = {
            "summary": summary_line(perms),
            "overall_risk": overall_risk(perms).label,
            "items": [
                {
                    "key": p.key,
                    "text": p.text,
                    "risk": p.risk.label,
                    "category": p.category.value,
                    "known": p.known,
                }
                for p in perms
            ],
        }
    if report.metadata:
        out["runtime"] = report.metadata.runtime
    if report.ref_info:
        out["download_size"] = report.ref_info.download_size
        out["installed_size"] = report.ref_info.installed_size
    return out


PLAN_VERBS = {"install-bundle": "install", "uninstall": "remove"}


def render_plan(plan: InstallPlan) -> str:
    """What a transaction will do, one line per app or runtime, then the totals."""
    lines = []
    for op in plan.ops:
        verb = PLAN_VERBS.get(op.action, op.action)
        kind = "runtime" if op.is_runtime else "app"
        size = f"{format_size(op.download_size):>9} download" if op.download_size else ""
        lines.append(f"  {verb:<8} {op.name} ({kind}) {size}")
    if plan.runtimes:
        count = len(plan.runtimes)
        lines.append(
            f"  This app needs {plural(count, 'shared part')} "
            f"({'runtime' if count == 1 else 'runtimes'}) that other apps can reuse."
        )
    if plan.download_size or plan.installed_size:
        download, disk = format_size(plan.download_size), format_size(plan.installed_size)
        lines.append(f"  Total: {download} to download, {disk} on disk.")
    return "\n".join(lines)


def render_windows_help(program) -> str:
    """What to do instead of installing a Windows program."""
    from porch.core.windows import HONESTY, LUTRIS_HONESTY, suggest

    s = suggest(program)
    lines = [
        f"“{program.name}” is a Windows program. Linux can't install it directly.",
        "",
    ]
    if s.native:
        lines.append(f"✔ {s.native.name} has a Linux version on Flathub. Install that instead:")
        lines.append(f"    porch {flathub_ref_url(s.native.flathub)}")
    if s.alternatives:
        lines.append(
            "Other good choices:"
            if s.native
            else f"There's no Linux version of {s.windows_name}, but these do the same job:"
        )
        lines += [f"  • {alt.name}: {alt.why}  (Flathub: {alt.flathub})" for alt in s.alternatives]
    lines.append("")
    if s.lutris:
        lines.append(f"Or let Porch set up {s.lutris.name} with Lutris:")
        lines.append(f"    porch install --windows {quote(program.path)}")
        lines.append(f"  Note: {LUTRIS_HONESTY.format(name=s.lutris.name)}")
    else:
        lines.append("Or let Porch set up the Windows program with Bottles:")
        lines.append(f"    porch install --windows {quote(program.path)}")
        lines.append(f"  Note: {HONESTY}")
    return "\n".join(lines)
