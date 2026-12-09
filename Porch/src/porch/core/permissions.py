# SPDX-License-Identifier: GPL-3.0-or-later
"""Translate Flatpak permissions into plain English.

This is Porch's "peephole": see what an app wants before letting it in.
Every permission becomes a :class:`Permission` with a sentence, a risk level
and a category. Permissions we don't know are never hidden; they're shown
as "Porch doesn't recognize this permission".
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from enum import Enum, IntEnum

from porch.core.metadata import AppMetadata, split_list
from porch.core.units import plural


class Risk(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3

    @property
    def label(self) -> str:
        return {Risk.LOW: "low", Risk.MEDIUM: "medium", Risk.HIGH: "high"}[self]


class Category(Enum):
    FILES = "Files"
    INTERNET = "Internet"
    HARDWARE = "Hardware"
    SYSTEM = "Background & System"

    @property
    def label(self) -> str:
        return self.value


CATEGORY_ORDER = [Category.FILES, Category.INTERNET, Category.HARDWARE, Category.SYSTEM]


@dataclass(frozen=True)
class Permission:
    key: str  # e.g. "filesystems=home:ro"
    text: str  # full sentence for the permission list
    risk: Risk
    category: Category
    phrase: str = ""  # short noun phrase for the one-line summary ("" = don't mention)
    known: bool = True


@dataclass
class PermissionSet:
    """The raw permissions, as lists of strings, from any source."""

    shared: list[str] = field(default_factory=list)
    sockets: list[str] = field(default_factory=list)
    devices: list[str] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    filesystems: list[str] = field(default_factory=list)
    persistent: list[str] = field(default_factory=list)
    session_talk: list[str] = field(default_factory=list)
    session_own: list[str] = field(default_factory=list)
    system_talk: list[str] = field(default_factory=list)
    system_own: list[str] = field(default_factory=list)

    @classmethod
    def from_metadata(cls, meta: AppMetadata) -> PermissionSet:
        ctx = meta.section("Context")
        perms = cls(
            shared=split_list(ctx.get("shared", "")),
            sockets=split_list(ctx.get("sockets", "")),
            devices=split_list(ctx.get("devices", "")),
            features=split_list(ctx.get("features", "")),
            filesystems=split_list(ctx.get("filesystems", "")),
            persistent=split_list(ctx.get("persistent", "")),
        )
        for section, talk, own in (
            ("Session Bus Policy", perms.session_talk, perms.session_own),
            ("System Bus Policy", perms.system_talk, perms.system_own),
        ):
            for name, policy in meta.section(section).items():
                policy = policy.strip()
                if policy == "talk":
                    talk.append(name)
                elif policy == "own":
                    own.append(name)
        return perms

    @classmethod
    def from_flathub_json(cls, data: dict | None) -> PermissionSet:
        """Build from the ``permissions`` dict in Flathub's summary API."""
        data = data or {}

        def lst(key: str) -> list[str]:
            return list(data.get(key) or [])

        def bus(key: str, policy: str) -> list[str]:
            return list((data.get(key) or {}).get(policy) or [])

        return cls(
            shared=lst("shared"),
            sockets=lst("sockets"),
            devices=lst("devices"),
            features=lst("features"),
            filesystems=lst("filesystems"),
            persistent=lst("persistent"),
            session_talk=bus("session-bus", "talk"),
            session_own=bus("session-bus", "own"),
            system_talk=bus("system-bus", "talk"),
            system_own=bus("system-bus", "own"),
        )


def _unknown(key: str, category: Category = Category.SYSTEM) -> Permission:
    return Permission(
        key=key,
        text=f"Porch doesn't recognize this permission: {key}",
        risk=Risk.MEDIUM,
        category=category,
        phrase="",
        known=False,
    )


# --- simple key=value tables ------------------------------------------------

F, NET, H, S = Category.FILES, Category.INTERNET, Category.HARDWARE, Category.SYSTEM
LOW, MED, HIGH = Risk.LOW, Risk.MEDIUM, Risk.HIGH

SHARED = {
    "network": ("Can connect to the internet", MED, NET, "the internet"),
    "ipc": ("Can share memory with other programs (needed by many older apps)", LOW, S, ""),
}

SOCKETS = {
    "wayland": ("Can show windows on your screen", LOW, S, ""),
    "fallback-x11": (
        "Can use the older X11 display system, but only if Wayland isn't available",
        LOW,
        S,
        "",
    ),
    "x11": (
        (
            "Uses the older X11 display system, which lets apps see other windows "
            "and what you type in them"
        ),
        MED,
        S,
        "other windows on your screen",
    ),
    "inherit-wayland-socket": ("Can show windows on your screen", LOW, S, ""),
    "pulseaudio": ("Can play sound and use your microphone", MED, H, "your microphone"),
    "cups": ("Can print", LOW, H, ""),
    "pcsc": ("Can use smart cards and security tokens", MED, H, "smart cards"),
    "ssh-auth": (
        "Can use your SSH keys to log in to other computers",
        HIGH,
        S,
        "your SSH keys",
    ),
    "gpg-agent": (
        "Can use your GPG keys to sign and decrypt things",
        HIGH,
        S,
        "your GPG keys",
    ),
    "session-bus": (
        "Can talk to every program on your desktop, which can be used to escape its sandbox",
        HIGH,
        S,
        "every program on your desktop",
    ),
    "system-bus": (
        "Can talk to every system service",
        HIGH,
        S,
        "all system services",
    ),
}

DEVICES = {
    "dri": ("Can use your graphics card for faster drawing", LOW, H, ""),
    "all": (
        "Can use your webcam, microphone, and other devices",
        HIGH,
        H,
        "your webcam and other devices",
    ),
    "kvm": ("Can run virtual machines", MED, H, "virtual machine support"),
    "shm": ("Can share memory with other programs", LOW, S, ""),
    "input": (
        "Can read game controllers and other input devices",
        MED,
        H,
        "game controllers",
    ),
    "usb": ("Can use USB devices directly", MED, H, "USB devices"),
}

FEATURES = {
    "devel": (
        "Can use developer tools that inspect other programs",
        HIGH,
        S,
        "developer tools",
    ),
    "multiarch": ("Can run 32-bit programs", LOW, S, ""),
    "bluetooth": ("Can use Bluetooth", MED, H, "Bluetooth"),
    "canbus": (
        "Can use CAN bus devices (used in cars and machines)",
        MED,
        H,
        "CAN bus devices",
    ),
    "per-app-dev-shm": ("Can share memory with other copies of itself", LOW, S, ""),
}

# D-Bus names. Patterns use shell-style wildcards. Order matters: first match wins.
SESSION_TALK = [
    (
        "org.freedesktop.Flatpak",
        "Can run any command outside its sandbox",
        HIGH,
        S,
        "running commands outside its sandbox",
    ),
    (
        "org.freedesktop.secrets",
        "Can read your saved passwords",
        HIGH,
        S,
        "your saved passwords",
    ),
    (
        "org.kde.kwalletd*",
        "Can read your saved passwords (KDE Wallet)",
        HIGH,
        S,
        "your saved passwords",
    ),
    (
        "org.gnome.keyring*",
        "Can read your saved passwords (GNOME Keyring)",
        HIGH,
        S,
        "your saved passwords",
    ),
    (
        "org.gnome.Shell.Screenshot",
        "Can take screenshots without asking",
        HIGH,
        S,
        "screenshots",
    ),
    (
        "org.kde.kwin.Screenshot",
        "Can take screenshots without asking",
        HIGH,
        S,
        "screenshots",
    ),
    ("ca.desrt.dconf", "Can change desktop settings directly", MED, S, "desktop settings"),
    (
        "org.gtk.vfs*",
        "Can open network shares and other places your file manager knows",
        MED,
        F,
        "network shares",
    ),
    ("org.freedesktop.Notifications", "Can show notifications", LOW, S, ""),
    ("org.freedesktop.ScreenSaver", "Can stop the screen from going to sleep", LOW, S, ""),
    ("org.freedesktop.FileManager1", "Can open folders in your file manager", LOW, S, ""),
    ("org.kde.StatusNotifierWatcher", "Can show an icon in the system tray", LOW, S, ""),
    ("org.kde.StatusNotifierItem*", "Can show an icon in the system tray", LOW, S, ""),
    ("com.canonical.AppMenu.Registrar", "Can show its menu in the top bar", LOW, S, ""),
    ("com.canonical.indicator.*", "Can show an icon in the system tray", LOW, S, ""),
    (
        "org.gnome.SettingsDaemon.MediaKeys",
        "Can react to media keys (play, pause…)",
        LOW,
        S,
        "",
    ),
    ("org.mpris.MediaPlayer2.*", "Can control music and video players", LOW, S, ""),
    (
        "org.freedesktop.portal.*",
        "Uses standard desktop features that ask before acting",
        LOW,
        S,
        "",
    ),
    ("org.a11y.Bus", "Works with screen readers and other accessibility tools", LOW, S, ""),
    (
        "org.freedesktop.Tracker*",
        "Can search the index of your files",
        MED,
        F,
        "your file search index",
    ),
    (
        "org.gnome.OnlineAccounts",
        "Can use the online accounts you've set up",
        HIGH,
        S,
        "your online accounts",
    ),
    (
        "org.freedesktop.PackageKit",
        "Can install and remove software",
        HIGH,
        S,
        "installing software",
    ),
    ("org.freedesktop.systemd1", "Can control system services", HIGH, S, "system services"),
]

SYSTEM_TALK = [
    (
        "org.freedesktop.NetworkManager",
        "Can see and change network settings",
        MED,
        NET,
        "network settings",
    ),
    ("org.freedesktop.UPower", "Can check your battery level", LOW, H, ""),
    (
        "org.freedesktop.login1",
        "Can tell when the computer goes to sleep or shuts down",
        LOW,
        S,
        "",
    ),
    (
        "org.freedesktop.Avahi",
        "Can find printers and other devices on your local network",
        LOW,
        NET,
        "",
    ),
    (
        "org.freedesktop.UDisks2",
        "Can mount, format and manage disks",
        HIGH,
        H,
        "your disks",
    ),
    ("org.bluez", "Can use Bluetooth", MED, H, "Bluetooth"),
    ("org.freedesktop.ModemManager1", "Can use mobile broadband modems", MED, H, "modems"),
    ("org.freedesktop.timedate1", "Can see and change the time and time zone", LOW, S, ""),
    ("org.freedesktop.hostname1", "Can see the computer's name", LOW, S, ""),
    ("org.freedesktop.GeoClue2", "Can find out where you are", HIGH, H, "your location"),
    (
        "org.freedesktop.PackageKit",
        "Can install and remove software",
        HIGH,
        S,
        "installing software",
    ),
    ("org.freedesktop.systemd1", "Can control system services", HIGH, S, "system services"),
    (
        "org.freedesktop.PolicyKit1",
        "Can ask for administrator permission",
        HIGH,
        S,
        "administrator access",
    ),
]


def _from_table(table: dict, kind: str, value: str, unknown_cat: Category) -> Permission:
    key = f"{kind}={value}"
    if value in table:
        text, risk, cat, phrase = table[value]
        return Permission(key, text, risk, cat, phrase)
    return _unknown(key, unknown_cat)


def _match_bus(rules: list, name: str) -> tuple | None:
    for pattern, *rest in rules:
        if fnmatch.fnmatchcase(name, pattern):
            return tuple(rest)
    return None


def translate_bus_name(name: str, policy: str, system: bool, app_id: str = "") -> Permission:
    bus = "system-bus" if system else "session-bus"
    key = f"{bus}:{policy}={name}"
    if policy == "talk":
        match = _match_bus(SYSTEM_TALK if system else SESSION_TALK, name)
        if match:
            text, risk, cat, phrase = match
            return Permission(key, text, risk, cat, phrase)
        where = "a system service" if system else "another program on your desktop"
        return Permission(key, f"Can talk to {where}: {name}", MED, S, "")
    # "own" = the app publishes a service under that name; the risk is low
    # unless it pretends to be somebody else.
    if app_id and (name == app_id or name.startswith(app_id + ".")):
        return Permission(key, "Offers its own service to other programs", LOW, S, "")
    if fnmatch.fnmatchcase(name, "org.mpris.MediaPlayer2.*"):
        return Permission(key, "Shows media controls (play, pause…) on your desktop", LOW, S, "")
    if fnmatch.fnmatchcase(name, "org.kde.StatusNotifierItem*"):
        return Permission(key, "Can show an icon in the system tray", LOW, S, "")
    return Permission(key, f"Offers a service to other programs under the name {name}", LOW, S, "")


# --- filesystems ------------------------------------------------------------

# The folders in your home folder that most apps ask for: xdg name → what people call it.
XDG_DIRS = {
    "xdg-desktop": "Desktop folder",
    "xdg-documents": "Documents folder",
    "xdg-download": "Downloads folder",
    "xdg-music": "Music folder",
    "xdg-pictures": "Pictures folder",
    "xdg-videos": "Videos folder",
    "xdg-templates": "Templates folder",
    "xdg-public-share": "Public folder",
}

# Hidden folders apps keep their own files in: (what's there, where it is).
XDG_HIDDEN = {
    "xdg-config": ("settings", "~/.config"),
    "xdg-data": ("app data", "~/.local/share"),
    "xdg-cache": ("cached files", "~/.cache"),
    "xdg-state": ("app state", "~/.local/state"),
}

# Whole-system and home access: path → (what the app can reach, short phrase for summaries).
WIDE_ACCESS = {
    "host": ("all your files, including other drives and system files", "all your files"),
    "host-os": ("the system's programs and libraries", "the system's programs"),
    "host-etc": ("the system's configuration files", "the system's configuration"),
    "host-root": ("every file on the computer", "every file on the computer"),
    "home": ("all files in your home folder", "all files in your home folder"),
    "~": ("all files in your home folder", "all files in your home folder"),
}
REMOVABLE_DRIVES = ("/media", "/run/media", "/mnt")
SYSTEM_FOLDERS = ("/dev", "/sys", "/proc", "/etc", "/usr", "/var", "/boot", "/home", "/root")

# Folders in the home folder that hold keys and passwords, or that let an app change
# what other programs do (and so get out of its sandbox): folder → what's in it.
SENSITIVE_HOME = {
    ".ssh": "your SSH keys",
    ".gnupg": "your GPG keys",
    ".password-store": "your saved passwords",
    ".local/share/keyrings": "your saved passwords",
    ".var/app": "the private data of your other apps",
    ".local/share/flatpak": "the settings that keep apps in their sandbox",
    ".config/autostart": "the list of programs that start when you log in",
    ".config/systemd": "the list of programs that start when you log in",
    ".local/share/applications": "your app menu entries",
    ".bashrc": "the commands your terminal runs when it starts",
    ".profile": "the commands that run when you log in",
}

RUNTIME_SOCKETS = {
    "pipewire-0": (
        "Can use PipeWire for sound, cameras and screen sharing",
        MED,
        H,
        "your camera and screen through PipeWire",
    ),
    "gvfsd": (
        "Can open network shares and other places your file manager knows",
        MED,
        F,
        "network shares",
    ),
    "speech-dispatcher": ("Can use text-to-speech", LOW, H, ""),
    "keyring": ("Can read your saved passwords", HIGH, S, "your saved passwords"),
    "at-spi": ("Works with screen readers and other accessibility tools", LOW, S, ""),
    "app/com.discordapp.Discord": ("Can share its status with Discord", LOW, S, ""),
    "discord-ipc-0": ("Can share its status with Discord", LOW, S, ""),
}


def translate_filesystem(entry: str) -> Permission:
    key = f"filesystems={entry}"
    path, _, mode = entry.partition(":")
    mode = mode or "rw"
    if mode not in ("ro", "rw", "create"):
        return _unknown(key, F)
    ro = mode == "ro"
    can = "Can see" if ro else "Can see and change"

    def perm(text: str, risk: Risk, phrase: str = "", cat: Category = F) -> Permission:
        return Permission(key, text, risk, cat, phrase)

    if path in WIDE_ACCESS:
        what, phrase = WIDE_ACCESS[path]
        return perm(f"{can} {what}", HIGH, phrase)

    head, _, sub = path.partition("/")
    if head in XDG_DIRS:
        folder = XDG_DIRS[head]
        if sub:
            text = f"{can} the “{sub}” folder inside your {folder}"
            return perm(text, LOW if ro else MED, f"part of your {folder}")
        return perm(f"{can} files in your {folder}", LOW if ro else MED, f"your {folder}")
    if head in XDG_HIDDEN:
        what, where = XDG_HIDDEN[head]
        if sub:
            return perm(f"{can} the {what} in {where}/{sub}", LOW if ro else MED)
        text = f"{can} the {what} of all your apps ({where})"
        return perm(text, HIGH, f"the {what} of all your apps")
    if head == "xdg-run":
        return _translate_runtime_socket(key, sub)
    if any(path == d or path.startswith(d + "/") for d in REMOVABLE_DRIVES):
        text = f"{can} files on USB sticks and other drives"
        return perm(text, MED if ro else HIGH, "USB sticks and other drives")
    if path.startswith(("~/", "home/")):
        inside = path.split("/", 1)[1].strip("/")
        folder = "~/" + inside
        for sensitive, what in SENSITIVE_HOME.items():
            if inside == sensitive or inside.startswith(sensitive + "/"):
                return perm(f"{can} {what} ({folder})", HIGH, what)
        return perm(f"{can} the folder {folder}", LOW if ro else MED, f"the folder {folder}")
    if path.startswith("/"):
        system = path == "/" or any(path == f or path.startswith(f + "/") for f in SYSTEM_FOLDERS)
        risk = HIGH if system else (LOW if ro else MED)
        return perm(f"{can} the system folder {path}", risk, f"the folder {path}")
    return _unknown(key, F)


def _translate_runtime_socket(key: str, sub: str) -> Permission:
    """``filesystems=xdg-run/…``: sockets of background services."""
    if sub in RUNTIME_SOCKETS:
        text, risk, cat, phrase = RUNTIME_SOCKETS[sub]
        return Permission(key, text, risk, cat, phrase)
    if fnmatch.fnmatchcase(sub, "discord-ipc-*"):
        return Permission(key, "Can share its status with Discord", LOW, S, "")
    text = f"Can talk to a background service through {sub or 'the runtime folder'}"
    return Permission(key, text, MED, S, "")


# --- putting it together ----------------------------------------------------


def translate(perms: PermissionSet, app_id: str = "") -> list[Permission]:
    """Translate everything, ignoring revoked (``!``) entries and duplicates."""
    out: list[Permission] = []
    seen: set[str] = set()

    def add(p: Permission) -> None:
        if p.key not in seen:
            seen.add(p.key)
            out.append(p)

    def active(values: list[str]) -> list[str]:
        return [v for v in values if v and not v.startswith("!")]

    for v in active(perms.shared):
        add(_from_table(SHARED, "shared", v, S))
    for v in active(perms.sockets):
        add(_from_table(SOCKETS, "sockets", v, S))
    for v in active(perms.devices):
        add(_from_table(DEVICES, "devices", v, H))
    for v in active(perms.features):
        add(_from_table(FEATURES, "features", v, S))
    for v in active(perms.filesystems):
        add(translate_filesystem(v))
    for v in active(perms.persistent):
        text = f"Keeps its own data in ~/{v}"
        add(Permission(f"persistent={v}", text, LOW, F, ""))
    for name in perms.session_talk:
        add(translate_bus_name(name, "talk", False, app_id))
    for name in perms.session_own:
        add(translate_bus_name(name, "own", False, app_id))
    for name in perms.system_talk:
        add(translate_bus_name(name, "talk", True, app_id))
    for name in perms.system_own:
        add(translate_bus_name(name, "own", True, app_id))

    # Wayland + fallback-x11 means X11 is only a fallback: hide the duplicate noise.
    keys = {p.key for p in out}
    if "sockets=x11" in keys and "sockets=wayland" in keys:
        out = [p for p in out if p.key != "sockets=fallback-x11"]
    return out


def grouped(permissions: list[Permission]) -> list[tuple[Category, list[Permission]]]:
    """Group by category (fixed order), riskiest first inside each group."""
    groups = []
    for cat in CATEGORY_ORDER:
        items = [p for p in permissions if p.category == cat]
        if items:
            items.sort(key=lambda p: (-p.risk, p.text))
            groups.append((cat, items))
    return groups


def overall_risk(permissions: list[Permission]) -> Risk:
    return max((p.risk for p in permissions), default=Risk.LOW)


def _join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return f"{', '.join(items[:-1])} and {items[-1]}"


def summary_line(permissions: list[Permission], max_items: int = 4) -> str:
    """One sentence: "This app can access the internet and your Documents folder"."""
    phrases: list[str] = []
    for p in sorted(permissions, key=lambda p: -p.risk):
        if p.phrase and p.phrase not in phrases:
            phrases.append(p.phrase)
    unknown = sum(1 for p in permissions if not p.known)
    if not phrases:
        if unknown:
            return "This app asks for permissions Porch doesn't recognize."
        return "This app doesn't need any special access."
    shown = phrases[:max_items]
    rest = len(phrases) - len(shown)
    if rest:
        shown.append(plural(rest, "other thing"))
    return f"This app can access {_join(shown)}."
