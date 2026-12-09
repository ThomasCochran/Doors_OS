# SPDX-License-Identifier: GPL-3.0-or-later
"""Logging to ``~/.local/state/porch/porch.log`` (and the terminal with --debug)."""

from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

LOGGER_NAME = "porch"


def log_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "porch"


def log_file() -> Path:
    return log_dir() / "porch.log"


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def setup_logging(debug: bool = False, to_file: bool = True) -> Path | None:
    """Configure Porch's logger. Safe to call more than once."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    path = None
    if to_file:
        try:
            log_dir().mkdir(parents=True, exist_ok=True)
            path = log_file()
            handler = logging.handlers.RotatingFileHandler(
                path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(fmt)
            handler.setLevel(logging.DEBUG if debug else logging.INFO)
            logger.addHandler(handler)
        except OSError:
            path = None  # a read-only home must never stop Porch from working

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("porch[%(levelname)s] %(name)s: %(message)s"))
    console.setLevel(logging.DEBUG if debug else logging.WARNING)
    logger.addHandler(console)
    logger.propagate = False
    return path
