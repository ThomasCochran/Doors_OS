# Changelog

All notable changes to Porch. Format: [Keep a Changelog](https://keepachangelog.com/),
versions: [SemVer](https://semver.org/). Porch is part of [Doors OS](../README.md).

## [0.1.0] — 2026-12-08 — First public release

Porch is new and still changing a lot; expect rough edges.

### What Porch does
- **Find Apps**: search Flathub by name or by what you want to do, and install from the results.
- **Flatpak** (`.flatpakref` files, Flathub links, `.flatpak` bundles): a step-by-step wizard
  shows the app's name, icon, developer (with Flathub's verified badge), every permission in
  plain English with a risk level, and the download and installed size, then installs it
  just for you (no password) with live progress, Cancel, Launch now and an optional
  desktop shortcut.
- **AppImage**: reads name and icon without running the file, explains that AppImages
  aren't sandboxed, helps when FUSE is missing, installs to `~/Applications` with a menu entry.
- **`.deb`** (Debian family only): strong full-access warning, the Flathub version if one
  exists, install and removal through PackageKit.
- **Windows `.exe` / `.msi`**: suggests the Linux version or an alternative, otherwise hands
  off to Bottles, with honest "may not work" wording.
- **Installed Apps**: search, uninstall (optionally with saved data), clean up unused shared parts.
- **Safety**: asks before adding any app source, never silently downgrades, plain-English
  errors for no internet, full disk, damaged files and end-of-life apps. The internet check
  actually tries to reach Flathub, so it works in virtual machines too.
- **Everyone**: screen reader names, keyboard mnemonics and shortcuts, follows light/dark mode.
- **Command line**: `porch inspect | install | remove | search | list | cleanup | integrate | setup-flathub`.
