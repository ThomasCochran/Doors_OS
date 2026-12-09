# SPDX-License-Identifier: GPL-3.0-or-later
"""Parsing a Flatpak ``metadata`` file (the key file shipped with every app)."""

from __future__ import annotations

import configparser
from dataclasses import dataclass, field

from porch.core.errors import BadFileError


def split_list(value: str) -> list[str]:
    """Split a key-file list (``a;b;c;``) into items."""
    return [item.strip() for item in value.split(";") if item.strip()]


@dataclass
class AppMetadata:
    name: str = ""
    runtime: str = ""
    sdk: str = ""
    command: str = ""
    sections: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def runtime_id(self) -> str:
        return self.runtime.split("/")[0] if self.runtime else ""

    @property
    def runtime_branch(self) -> str:
        parts = self.runtime.split("/")
        return parts[2] if len(parts) >= 3 else ""

    def section(self, name: str) -> dict[str, str]:
        return self.sections.get(name, {})


def parse_metadata(data: bytes | str) -> AppMetadata:
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        raise BadFileError("The app's details are damaged.", str(exc)) from exc

    sections = {name: dict(parser[name]) for name in parser.sections()}
    group = "Application" if "Application" in sections else "Runtime"
    main = sections.get(group, {})
    return AppMetadata(
        name=main.get("name", ""),
        runtime=main.get("runtime", ""),
        sdk=main.get("sdk", ""),
        command=main.get("command", ""),
        sections=sections,
    )
