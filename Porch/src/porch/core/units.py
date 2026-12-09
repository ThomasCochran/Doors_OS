# SPDX-License-Identifier: GPL-3.0-or-later
"""Human-friendly numbers: sizes and counts."""


def plural(count: int, word: str, plural_word: str = "") -> str:
    """``plural(1, "app")`` → ``"1 app"``, ``plural(3, "app")`` → ``"3 apps"``."""
    return f"{count} {word if count == 1 else plural_word or word + 's'}"


def format_size(num_bytes: int | None) -> str:
    """``1955737`` → ``"2.0 MB"``. Uses decimal units, like file managers do."""
    if num_bytes is None:
        return "unknown"
    size = float(num_bytes)
    for unit in ("bytes", "kB", "MB", "GB"):
        if abs(size) < 1000 or unit == "GB":
            if unit == "bytes":
                return f"{int(size)} bytes"
            return f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} TB"  # pragma: no cover
