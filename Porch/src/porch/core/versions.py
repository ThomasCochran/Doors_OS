# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare app version strings ("1.10.2" > "1.9", "2.0beta" < "2.0")."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"(\d+|[a-zA-Z]+|~)")
_PRE = {"alpha", "beta", "rc", "pre", "dev", "a", "b"}


def _key(version: str) -> list[tuple[int, int | str]]:
    """Split into comparable parts; pre-release words sort before the release."""
    key: list[tuple[int, int | str]] = []
    for token in _TOKEN.findall(version.strip().lower().lstrip("v")):
        if token.isdigit():
            key.append((2, int(token)))
        elif token == "~" or token in _PRE:
            key.append((0, token))
        else:
            key.append((1, token))
    key.append((1, ""))  # end marker: "2.0" > "2.0beta", "2.0.1" > "2.0"
    return key


def compare_versions(a: str, b: str) -> int:
    """Return -1 if a < b, 0 if equal, 1 if a > b."""
    ka, kb = _key(a), _key(b)
    return (ka > kb) - (ka < kb)
