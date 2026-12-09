# Permission wording: Porch vs. GNOME Software vs. Flatseal

Porch writes every permission as a short sentence starting with **"Can …"**,
in words a non-technical person understands, and never hides a permission it
doesn't know. The full table lives in `src/porch/core/permissions.py`, and every
entry is unit-tested in `tests/test_permissions.py`.

The comparison below uses GNOME Software 4x's safety-rating strings and
Flatseal's labels (from their source code, recalled for this review; re-check
against the current releases before 1.0).

| Permission | GNOME Software | Flatseal | Porch | Porch risk |
|---|---|---|---|---|
| `shared=network` | "Network access: Can access the internet" | "Network" | Can connect to the internet | medium |
| `filesystems=home` | "User Storage: Can read/write all data in your home directory" | "All user files" | Can see and change all files in your home folder | high |
| `filesystems=host` | "Full File System Read/Write Access" | "All system files" | Can see and change all your files, including other drives and system files | high |
| `filesystems=xdg-download` | "Download Folder Read/Write Access" | "Download directory" | Can see and change files in your Downloads folder | medium |
| `…:ro` variants | "…Read Access" | (shown via path suffix) | Can **see** files in … | one level lower (except home/host) |
| `devices=all` | "Devices: Can access system devices such as webcams or gaming controllers" | "All devices (e.g. webcam)" | Can use your webcam, microphone, and other devices | high |
| `sockets=x11` | "Legacy Windowing System: Uses a legacy windowing system" | "X11 windowing system" | Uses the older X11 display system, which lets apps see other windows and what you type in them | medium |
| `sockets=pulseaudio` | (not rated) | "PulseAudio sound server" | Can play sound and use your microphone | medium |
| `sockets=session-bus` | "Session Services: Can access D-Bus services on the session bus" | "D-Bus session bus" | Can talk to every program on your desktop, which can be used to escape its sandbox | high |
| `sockets=system-bus` | "System Services: Can access D-Bus services on the system bus" | "D-Bus system bus" | Can talk to every system service | high |
| `talk=org.freedesktop.Flatpak` | "Sandbox escape: Can escape the sandbox and circumvent any other restrictions" | (listed by name) | Can run any command outside its sandbox | high |
| `talk=ca.desrt.dconf` / `xdg-config/dconf` | "Settings: Can change settings" | (listed by name) | Can change desktop settings directly | medium |
| `sockets=ssh-auth` | (not rated) | "Secure Shell agent" | Can use your SSH keys to log in to other computers | high |
| `features=devel` | (not rated) | "Development syscalls (e.g. ptrace)" | Can use developer tools that inspect other programs | high |
| unknown | "Unknown permissions" | (shows raw value) | Porch doesn't recognize this permission: `<raw>` | medium |

## Differences on purpose

- **Microphone vs. sound.** GNOME Software doesn't rate `pulseaudio`, but it
  *does* give microphone access, which people care about. Porch says so.
- **X11 is explained, not just named.** "Legacy windowing system" means nothing
  to most people, so Porch says *why* it matters.
- **`fallback-x11` is low risk** because it's only used when Wayland is missing.
  When an app asks for both `x11` and `fallback-x11`, only `x11` is shown.
- **Read-only xdg folders drop one risk level**, but `home:ro` and `host:ro`
  stay high: reading all your files is a privacy problem on its own.
- **`own=` D-Bus names are low risk**: they let the app offer a service,
  not reach into others.

## Real-app findings (from the fixtures)

Flathub's JSON API leaves out `features`, `persistent` and the system bus
policy. Firefox's `features=devel` and NetworkManager access only show up in
the real metadata file, which confirms decision 0001 (read the metadata via
the peek installation; use the API only as a fallback).
