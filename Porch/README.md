<img src="src/porch/data/icons/io.github.darktardigrade.Porch.svg" width="96" alt="Porch icon">

# Porch

**A friendly, step-by-step installer for Linux apps.** Double-click a downloaded app file,
or search for one, and Porch walks you through what you're getting, what it can access
and how much space it needs, then installs it. It's the "Next, Next, Finish" installer
Windows users already know, built for [Doors OS](../README.md) and working on most Linux
desktops.

> **Version 0.1.2, the first public release.** Porch works, but it's new and still
> changing a lot. If something looks wrong, see [When something goes wrong](#when-something-goes-wrong).

**Contents:** [Getting Porch](#getting-porch) · [A tour of Porch](#a-tour-of-porch) ·
[Installing an app](#installing-an-app) · [Finding new apps](#finding-new-apps) ·
[Kinds of app files](#kinds-of-app-files) · [Removing apps](#removing-apps) ·
[Settings](#settings) · [Keyboard shortcuts](#keyboard-shortcuts) ·
[When something goes wrong](#when-something-goes-wrong) · [Command line](#command-line) ·
[Working on Porch](#working-on-porch) · [License](#license)

---

## Getting Porch

**On Doors OS:** it's already there. Click the Doors logo; Porch is in your favorites.
Downloaded app files already open in Porch.

**Anywhere else (from source):**

```sh
meson setup build --prefix=/usr
meson compile -C build && meson test -C build
sudo meson install -C build
porch integrate          # make Porch open app files when you double-click them (just for you)
```

Porch needs Python 3.11+, PyGObject, GTK 4, libadwaita 1.4+ and libflatpak (PackageKit for
`.deb` files). `porch integrate --undo` takes the double-click setup back out.
To try it without installing: `PYTHONPATH=src python3 -m porch [FILE]`.
Packaging for Debian/Ubuntu (`.deb`) and Arch (AUR) is in [`packaging/`](packaging/).

## A tour of Porch

Open **Porch** from your app menu (without a file) and you get its main window:

| Part of the window | What it's for |
|---|---|
| **Installed Apps** tab | Every app Porch can remove, with its size. Type to search, press **Uninstall**. |
| **Find Apps** tab | Search Flathub, the main app store for Linux, and install apps from it. |
| **Open App File…** (top left) | Pick a file you downloaded, if double-clicking it didn't open Porch. |
| 🔍 button (top right) | Search the Installed Apps list (**Ctrl+F**). |
| ☰ menu (top right) | **Preferences**, **Keyboard Shortcuts**, **About Porch**. |
| "Flathub isn't set up yet" bar | Shows up only if this computer can't install from Flathub yet; press **Set Up**. |

When you open an app file, Porch opens a separate **install window** for it instead: the
step-by-step wizard below.

## Installing an app

1. **Get the app**: double-click a file you downloaded (from an app's website, or the
   *Install* button on [flathub.org](https://flathub.org)), or press **Install** on the
   Find Apps tab. Porch opens.
2. **Welcome**: check it's the app you expected and who made it. A blue
   *Verified developer* badge means Flathub has confirmed who publishes it.
3. **What it can access**: every permission in plain English, grouped into Files,
   Internet, Hardware and System, each marked low, medium or high risk. Orange and red
   items deserve a moment's thought: does a calculator really need your webcam?
4. **Ready to install**: how much will be downloaded, how much disk space it needs, and
   who it's installed for. Tick *Add a shortcut to the desktop* if you like, then press
   **Install**.
5. **Finished**: press **Launch now**, or find the app in your app menu later.

**Back** and **Cancel** work at every step. Nothing changes on your computer until you press
Install, and a cancelled install cleans up after itself. If the app is already installed,
Porch says so and offers to open or update it instead.

## Finding new apps

Go to the **Find Apps** tab and type an app's name, or what you want to do: "photo
editor", "music", "office". Each result shows the app's icon, what it does, who makes it,
and a ✔ if Flathub has verified the developer. Apps you already have say *Installed*;
press **Install** on any other one and you get the usual steps above, permissions page
included.

Porch only shows apps that open in a window and run on your computer. Finding apps needs
the internet; without it Porch says so and gives you a **Try Again** button.

## Kinds of app files

| You downloaded… | What Porch does |
|---|---|
| `.flatpakref` (most Flathub apps) | Shows the app's details and permissions, then downloads and installs it |
| `.flatpak` | The whole app in one file, so it works offline. Warns you if it isn't signed |
| `.AppImage` | Explains that AppImages aren't sandboxed (they can reach all your files), helps if FUSE is missing, keeps it in `~/Applications` and adds it to your app menu |
| `.deb` (Debian, Ubuntu, Mint, Zorin…) | A clear warning that it gets full access to your computer, the Flathub version instead if there is one, then installs it (asks for your password) |
| `.exe` / `.msi` (Windows programs) | Suggests the Linux version or a Linux app that does the same job; otherwise sets the program up itself with Bottles (its own bottle, installer run, menu entries) or, for game launchers, with Lutris's install script, honestly saying it may not work |

More detail: [AppImages](docs/appimage.md) · [Debian packages](docs/deb.md) ·
[Windows programs](docs/windows-alternatives.md).

## Removing apps

Open Porch, stay on **Installed Apps**, and press **Uninstall** next to the app.
*Also delete my saved data* is off by default: leave it off if you might install the app
again. Afterwards Porch may offer to remove "shared parts" no app needs any more, which
frees disk space.

## Settings

☰ menu → **Preferences** (**Ctrl+,**):

- **Install apps for**: *Just me* (the default, no password needed) or *Everyone on this computer*.
- **AppImage folder**: where AppImages are kept (default `~/Applications`).
- **Show advanced details**: technical names of permissions, shared parts and errors.

## Keyboard shortcuts

| Keys | Does |
|---|---|
| **Enter** / **Escape** / **Alt+B** | Next / Cancel / Back, in the install window |
| **Ctrl+O** | Open an app file |
| **Ctrl+F** | Search (installed apps, or the Find Apps search box) |
| **Ctrl+,** | Preferences |
| **Ctrl+?** | Show all shortcuts |
| **Ctrl+W** / **Ctrl+Q** | Close the window / quit Porch |

Porch also works with screen readers, and follows your light/dark, large-text and
high-contrast settings.

## When something goes wrong

Porch explains problems in plain words (no internet, not enough disk space, a damaged
file) and usually offers **Try Again**. Press **Show details** for the technical text.

To report a problem, open an issue on GitHub and include:

- what you clicked and what you expected,
- Porch's log: `~/.local/state/porch/porch.log`,
- or run Porch from a terminal with `porch --debug FILE` and copy what it prints.

## Command line

Everything Porch does in its windows also works in a terminal:

```sh
porch                              # open the main window
porch FILE                         # open the install window for a file
porch inspect FILE                 # what is it, what can it access (--json, --offline)
porch install FILE                 # install it, asking first (--yes, --dry-run, --user/--system)
porch install --windows FILE.exe   # set a Windows program up with Bottles (or Lutris)
porch search WORDS                 # find apps on Flathub (--json)
porch list [WORDS]                 # installed apps (--json)
porch remove APP_ID                # uninstall (--delete-data also removes its saved data)
porch cleanup                      # remove shared parts no app uses any more
porch setup-flathub                # add Flathub as an app source
porch integrate                    # make Porch open app files on double-click (--undo)
```

`FILE` can also be a web link to a `.flatpakref`. `porch COMMAND --help` lists every option.

## Working on Porch

| Folder | What's in it |
|---|---|
| [`src/porch/core/`](src/porch/core/) | Everything that does the work, no windows: reading app files, permissions in plain English, installing, Flathub search |
| [`src/porch/gui/`](src/porch/gui/) | The windows (GTK 4 + libadwaita): main window and its tabs, install wizard, uninstall |
| [`src/porch/cli.py`](src/porch/cli.py) | The `porch` command |
| [`tests/`](tests/) | Unit tests; `tests/gui/` (windows, headless) and `tests/live/` (real Flathub) run when asked |
| [`docs/`](docs/) | User guide, architecture, decisions, packaging and release notes: start at the [docs index](docs/README.md) |
| [`data/`](data/), [`packaging/`](packaging/), [`scripts/`](scripts/) | App info for software centers, `.deb`/AUR packaging, build and test scripts |

Quick checks: `python3 -m pytest -q`. Everything at once (lint, unit, headless GUI, live
Flathub, real installs into a private folder, Meson, `.deb`, AppStream, `makepkg`):
`./scripts/smoke_test.sh`, which writes nothing outside this folder. Read
[`docs/architecture.md`](docs/architecture.md) for where to change what, and
[`CONTRIBUTING.md`](CONTRIBUTING.md) before sending changes. What changed in each version
is in [`CHANGELOG.md`](CHANGELOG.md).

## License

Porch is free software: you can redistribute it and/or modify it under the terms of the
**GNU General Public License, version 3 or (at your option) any later version**. See
[`LICENSE`](LICENSE).
