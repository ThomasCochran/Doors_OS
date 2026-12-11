# SPDX-License-Identifier: GPL-3.0-or-later
"""Porch's own record of apps Flatpak doesn't track (AppImages, .deb packages,
Windows programs set up in Bottles).

Stored as JSON in ``~/.local/share/porch/registry.json``. Writes are atomic
(write to a temporary file, then rename), so a crash can't corrupt it.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from porch.core.log import get_logger
from porch.core.paths import data_dir

log = get_logger("registry")
VERSION = 1


@dataclass
class RegistryEntry:
    app_id: str
    kind: str  # "appimage", "deb" or "windows"
    name: str
    version: str = ""
    path: str = ""  # the installed file (AppImage), package name (deb) or bottle (windows)
    desktop_file: str = ""
    icon: str = ""
    installed_size: int = 0
    installed_at: float = field(default_factory=time.time)
    extra: dict = field(default_factory=dict)


class Registry:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "registry.json"

    def _load(self) -> dict[str, RegistryEntry]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            # Keep the broken file for inspection; start fresh rather than crash.
            log.error("registry unreadable (%s); moving it aside", exc)
            try:
                self.path.rename(self.path.with_suffix(f".broken-{int(time.time())}"))
            except OSError:
                pass
            return {}
        apps = raw.get("apps") if isinstance(raw, dict) else None
        entries = {}
        for item in apps if isinstance(apps, list) else []:
            try:
                entry = RegistryEntry(**item)
            except TypeError:
                continue
            if isinstance(entry.app_id, str) and isinstance(entry.name, str):
                entries[entry.app_id] = entry
        return entries

    def _save(self, entries: dict[str, RegistryEntry]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": VERSION, "apps": [asdict(e) for e in entries.values()]}
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".registry-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def entries(self) -> list[RegistryEntry]:
        return sorted(self._load().values(), key=lambda e: e.name.lower())

    def get(self, app_id: str) -> RegistryEntry | None:
        return self._load().get(app_id)

    def add(self, entry: RegistryEntry) -> None:
        entries = self._load()
        entries[entry.app_id] = entry
        self._save(entries)
        log.info("registry: added %s (%s)", entry.app_id, entry.kind)

    def remove(self, app_id: str) -> RegistryEntry | None:
        entries = self._load()
        entry = entries.pop(app_id, None)
        if entry is not None:
            self._save(entries)
            log.info("registry: removed %s", app_id)
        return entry
