# SPDX-License-Identifier: GPL-3.0-or-later
"""Errors that carry a plain-language message for people, plus technical details."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class PorchError(Exception):
    """An error Porch can explain to a normal person.

    ``message`` is what we show in big letters; ``details`` is the technical
    text that goes behind a "Show details" expander or into the log.
    """

    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.message = message
        self.details = details

    def __str__(self) -> str:
        return self.message


class BadFileError(PorchError):
    """The file is broken, empty, or not the kind of file it claims to be."""


@contextmanager
def reading(path: Path) -> Iterator[None]:
    """Turn "missing", "is a folder" and "not allowed" while reading ``path`` into a
    friendly :class:`BadFileError`."""
    try:
        yield
    except FileNotFoundError as exc:
        raise BadFileError(f"Porch can't find the file “{path.name}”.", str(exc)) from exc
    except IsADirectoryError as exc:
        raise BadFileError(f"“{path.name}” is a folder, not an app file.", str(exc)) from exc
    except PermissionError as exc:
        raise BadFileError(f"Porch isn't allowed to read “{path.name}”.", str(exc)) from exc


class MetadataUnavailableError(PorchError):
    """We could not look up details about the app (usually no internet)."""


class CancelledError(PorchError):
    """The person pressed Cancel (or Ctrl+C)."""


class AlreadyInstalledError(PorchError):
    """The app is already there; offer to open or update it instead."""


# --- turning library errors into plain language -----------------------------

FLATPAK_DOMAIN = "flatpak-error-quark"
GIO_DOMAIN = "g-io-error-quark"

# libflatpak's FlatpakError codes → (message, error class)
FLATPAK_MESSAGES: dict[int, tuple[str, type[PorchError]]] = {
    0: ("This app is already installed.", AlreadyInstalledError),
    1: ("This app isn't installed.", PorchError),
    3: ("This app is already installed from a different source.", AlreadyInstalledError),
    4: ("The installation was cancelled.", CancelledError),
    6: (
        (
            "This app needs a newer version of Flatpak than this computer has. "
            "Update your system and try again."
        ),
        PorchError,
    ),
    7: ("The app's source (repository) isn't set up on this computer.", PorchError),
    8: ("A part this app needs to run (its runtime) couldn't be found.", PorchError),
    9: ("A newer version of this app is already installed.", PorchError),
    10: ("This app link points to something that doesn't exist.", BadFileError),
    11: ("The downloaded data is damaged. Please try again.", PorchError),
    12: (
        "This app's source can't be trusted: its security signature is missing or wrong.",
        PorchError,
    ),
    13: (
        "Flatpak couldn't set up the app. Your Flatpak installation may need repair.",
        PorchError,
    ),
    14: ("The app was installed, but couldn't be added to the app menu.", PorchError),
    15: ("That source is still being used by installed apps.", PorchError),
    16: ("Other apps still need this part, so it can't be removed.", PorchError),
    17: ("The app's name isn't valid.", BadFileError),
    18: ("There isn't enough free disk space to install this app.", PorchError),
    19: ("This was installed by a different user.", PorchError),
    21: (
        "This app couldn't be found in its source. It may have been removed or renamed.",
        PorchError,
    ),
    22: ("Porch isn't allowed to do that. You may need an administrator password.", PorchError),
    23: ("Signing in to the app's source failed.", PorchError),
    24: (
        "You aren't allowed to install this app. It may need to be purchased first.",
        PorchError,
    ),
}

# Gio.IOErrorEnum codes
GIO_MESSAGES: dict[int, tuple[str, type[PorchError]]] = {
    1: ("A file Porch needed is missing.", PorchError),
    12: ("There isn't enough free disk space.", PorchError),
    14: ("Porch isn't allowed to do that. You may need an administrator password.", PorchError),
    19: ("The installation was cancelled.", CancelledError),
    24: ("The connection timed out. Check your internet connection and try again.", PorchError),
}

NETWORK_HINTS = (
    "could not resolve",
    "couldn't resolve",
    "resolving",
    "network is unreachable",
    "connection refused",
    "timeout was reached",
    "timed out",
    "failed to connect",
    "no route to host",
    "temporary failure in name resolution",
    "while fetching",
)
NETWORK_MESSAGE = "Porch couldn't reach the internet. Check your connection and try again."


def explain_error(domain: str, code: int, message: str) -> PorchError:
    """Turn a (domain, code, message) triple from GLib into a :class:`PorchError`."""
    details = f"{domain}:{code}: {message}"
    lower = (message or "").lower()
    if any(hint in lower for hint in NETWORK_HINTS) and not (
        domain == FLATPAK_DOMAIN and code in (4, 18)
    ):
        return PorchError(NETWORK_MESSAGE, details)
    if "no space left" in lower:
        return PorchError(FLATPAK_MESSAGES[18][0], details)
    table = {FLATPAK_DOMAIN: FLATPAK_MESSAGES, GIO_DOMAIN: GIO_MESSAGES}.get(domain, {})
    if code in table:
        text, cls = table[code]
        return cls(text, details)
    if "gpg" in lower or "signature" in lower:
        return PorchError(FLATPAK_MESSAGES[12][0], details)
    return PorchError("Something went wrong while installing.", details)


def from_glib(exc: BaseException) -> PorchError:
    if isinstance(exc, PorchError):
        return exc
    return explain_error(
        str(getattr(exc, "domain", "")),
        int(getattr(exc, "code", -1)),
        str(getattr(exc, "message", exc)),
    )


def as_porch_error(exc: BaseException, message: str) -> PorchError:
    """``exc`` itself if Porch can already explain it, else ``message`` (details: ``exc``)."""
    return exc if isinstance(exc, PorchError) else PorchError(message, repr(exc))
