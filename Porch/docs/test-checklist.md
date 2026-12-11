# Release test checklist

Run both parts on fresh VMs (GNOME Boxes, virt-manager or VirtualBox) and take a snapshot
first. 🤖 = also covered automatically by `scripts/smoke_test.sh`, which runs on CachyOS.

## 1. Everyday use

Tick per distro.

| # | Test | Mint 22 | Zorin 18 | Ubuntu 24.04 | Fedora | CachyOS |
|---|---|---|---|---|---|---|
| 1 | Install Porch from its package (.deb / RPM-less: source / AUR) | ☐ | ☐ | ☐ | ☐ | 🤖 makepkg build |
| 2 | `porch integrate`; double-click `.flatpakref` opens Porch | ☐ | ☐ | ☐ | ☐ | 🤖 xdg-mime (sandboxed) |
| 3 | Install Calculator from a Flathub `.flatpakref` | ☐ | ☐ | ☐ | ☐ | 🤖 real install (tiny runtime, private folder) |
| 4 | Permissions page wording sensible for Firefox, Spotify, OBS | ☐ | ☐ | ☐ | ☐ | 🤖 unit tests |
| 5 | Cancel mid-install; nothing left behind | ☐ | ☐ | ☐ | ☐ | 🤖 GUI test (fake) |
| 6 | Offline → Try Again | ☐ | ☐ | ☐ | ☐ | 🤖 GUI test (fake) |
| 7 | Already installed → Open / Update | ☐ | ☐ | ☐ | ☐ | 🤖 |
| 8 | `.flatpak` bundle (signed + unsigned) | ☐ | ☐ | ☐ | ☐ | 🤖 real install |
| 9 | AppImage install → menu entry → launch → uninstall | ☐ | ☐ | ☐ | ☐ | 🤖 (synthetic + appimagetool read) |
| 10 | AppImage without FUSE → no-FUSE mode works | ☐ | ☐ | ☐ | ☐ | 🤖 menu entry check |
| 11 | `.deb` install/remove via PackageKit | ☐ | ☐ | ☐ | n/a | n/a (hidden 🤖) |
| 12 | `.exe` → Linux version / set up with Bottles or Lutris | ☐ | ☐ | ☐ | ☐ | 🤖 |
| 13 | Installed Apps: search, uninstall with/without data, cleanup | ☐ | ☐ | ☐ | ☐ | 🤖 real app round trip |
| 14 | Orca, keyboard-only, large text, high contrast | ☐ | ☐ | ☐ | ☐ | 🤖 names/mnemonics only |
| 15 | Startup < 1 s, memory < 250 MB | ☐ | ☐ | ☐ | ☐ | 🤖 0.27 s / 103 MB |

## 2. When things go wrong

The automated tests cover each of these with fakes; this checks them on a real system.

| # | Scenario | How | Expected |
|---|---|---|---|
| 1 | Normal install | double-click Calculator `.flatpakref` | wizard → installs → Launch now opens it |
| 2 | No internet | disconnect the VM network, open a `.flatpakref` | "You're not connected to the internet" + Try Again; reconnect → Try Again works |
| 3 | Low disk | fill the disk (`fallocate -l 95% big.img`), install LibreOffice | "There isn't enough free disk space…" with numbers, before downloading |
| 4 | Already installed | open Calculator's file again | "Calculator is already installed" + Open |
| 5 | Update available | install an older commit (`flatpak update --commit=…`), open the file | Update button → updates |
| 6 | Older bundle | install v2 bundle, open v1 bundle | "A newer … is already installed", no install |
| 7 | Broken file | open a truncated `.flatpakref` / random `.flatpak` | friendly error, never a crash |
| 8 | No Flathub | `flatpak remote-delete --user flathub`, open Porch without a file | banner "Flathub … isn't set up yet" → Set Up works |
| 9 | EOL runtime | open a `.flatpakref` for an app on an EOL runtime | warning on the Welcome page |
| 10 | Verified badge | Firefox `.flatpakref` | "Verified developer" shown |
| 11 | Log | `porch --debug app.flatpakref` | debug output; `~/.local/state/porch/porch.log` written |
