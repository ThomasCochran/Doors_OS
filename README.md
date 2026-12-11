<img src="assets/Doors_Logo.svg" width="96" alt="Doors OS logo">

# Doors OS

*Warning: about 90% of this was vibe-coded by Claude, and I’ve barely tested it. In a future update I will make it more human, clean, and personalized, but for now I just want it to work.*

**A friendly Linux desktop for people coming from Windows.** One solid Ubuntu LTS base, a
thin layer of Doors settings and apps on top, and no terminal needed in everyday use.

> **Doors is brand new (version 0.1.7).** Right now you build it yourself: you install
> Ubuntu Server, and a setup script called Carpentor turns it into Doors. Soon Doors will
> be a real operating system with its own installer: download it, put it on a USB stick,
> install, done. Until then, expect rough edges and big changes.

## Get it running

You need a computer or a virtual machine (VirtualBox works well) and an internet connection.

1. **Install [Ubuntu Server 26.04 LTS](https://ubuntu.com/download/server).** Use the
   defaults. The user account you create becomes your Doors login. You can skip the
   optional "featured snaps".
2. **Log in** at the text prompt with that user name and password.
3. **Get git and download Doors:**
   ```bash
   sudo apt update && sudo apt install -y git
   git clone https://github.com/ThomasCochran/Doors_OS.git
   cd Doors_OS
   ```
4. **Run Carpentor** as your normal user (not with `sudo`). It asks for your password once:
   ```bash
   ./Carpentor.sh
   ```
   It takes a while: it downloads the desktop, updates, Chromium, the theme and Porch.
   When it's done it offers to reboot. Say yes: the reboot is needed.
5. **Log in** on the Doors login screen. Welcome to Doors.

**Options:** `./Carpentor.sh --dark` starts Doors in dark mode (light is the default), and
`--no-reboot` skips the reboot question.
**Something went wrong?** The full log is in `/var/log/carpentor.log`. It's safe to run
Carpentor again: it simply redoes every step.

## Updating Doors

To bring a Doors computer up to the newest version, open Terminal and run:

```bash
cd ~/Doors_OS     # the folder you downloaded Doors into
git pull          # only needed the first time: Doors 0.1.0 didn't have Update.sh yet
./Update.sh
```

Run it as your normal user (not with `sudo`); it asks for your password once. Update:

1. downloads the newest Doors,
2. checks which Doors this computer has (`cat /etc/doors-release` shows it too),
3. keeps your light/dark choice and redoes the Doors setup with the new files (through
   Carpentor),
4. updates your apps and system packages and clears out leftovers,
5. offers to reboot if the update needs it.

If Doors is already the newest version, it skips straight to updating apps and packages,
so it's also the one-step way to keep everything on the computer up to date. It works from
any older Doors.

**Options:** `--force` redoes the whole Doors setup even when it's up to date, `--dark` /
`--light` change the default mode, `--no-pull` uses the files in the folder as they are,
and `--no-reboot` skips the reboot question. `./Update.sh --help` explains them all.
**Something went wrong?** The log is in `/var/log/doors-update.log` (and Carpentor's part
in `/var/log/carpentor.log`). It's safe to run Update again.

## Using Doors

If you've used Windows, you already know your way around.

| You want to… | In Doors |
|---|---|
| open an app | Click the **Doors logo** in the bottom-left corner. Your favorites are on the left: Chromium (web browser), Files, Porch, System Settings and Terminal. Or start typing the app's name. |
| browse the web | **Chromium**, from the menu or the shortcut on the desktop. It opens every web link. |
| find and install new apps | Open **Porch** and use the **Find Apps** tab. See [Porch](#porch-installing-apps-without-the-headache) below. |
| install something you downloaded | Double-click it. App files (`.flatpakref`, `.flatpak`, `.AppImage`, `.deb`, even Windows `.exe` and `.msi`) open in Porch, from Files, the desktop or Chromium's downloads. |
| remove an app | Open **Porch**, **Installed Apps** tab, press **Uninstall**. |
| switch between light and dark | Menu → **Dark Mode** or **Light Mode**. One click changes everything. |
| change the wallpaper | Right-click the desktop → **Change Desktop Background**. The Doors wallpapers are listed there. |
| get back something you deleted | It's in the **Recycle Bin** on the desktop. |
| update Doors and your apps | Run `./Update.sh` in the Doors folder. See [Updating Doors](#updating-doors). |
| change other settings | Menu → **System Settings**. |

Arrange the desktop icons however you like: they stay where you put them.

## Porch: installing apps without the headache

<img src="Porch/src/porch/data/icons/io.github.darktardigrade.Porch.svg" width="64" alt="Porch icon">

Installing apps is where most people give up on Linux. Porch is Doors' answer: the
"Next, Next, Finish" installer Windows users know, but honest about what you're installing.

- **Double-click and go.** Porch handles every common app format, and tells you in plain
  English what each one means.
- **See what an app can access *before* it's installed:** your files, webcam,
  microphone, the internet. Every permission gets a plain-English sentence and a
  low/medium/high risk level. Does a calculator really need your webcam?
- **Find Apps:** search all of Flathub, the main app store for Linux, by name or by what
  you want to do ("photo editor"). Verified developers get a ✔.
- **Downloaded a Windows program?** Porch suggests the Linux version or a good
  alternative. If you want the Windows program anyway, press **Set Up** and Porch does the
  work for you: it installs Bottles, gives the program its own Windows space, runs its
  installer and puts it in your app menu. Game launchers (Epic, GOG Galaxy, Battle.net, EA
  app, Ubisoft Connect, Rockstar) are set up with Lutris's tested install scripts instead.
  No need to learn Bottles or Lutris yourself.
- **Safe by default:** installs just for you without a password, asks before adding any
  new app source, never quietly downgrades an app, and explains problems (no internet,
  full disk, damaged file) in words a person can act on.
- **For everyone:** works with the keyboard and screen readers, and switches between light
  and dark along with Doors (or stays light or dark: Porch menu → **Preferences** →
  **Appearance**). Its buttons use the Doors green.

More in [Porch's README](Porch/README.md).

## Known problems

- **Steam (from Find Apps) says to install `steam-devices`.** That's the system's rules for
  game controllers, which a Flatpak app can't install itself. Carpentor now installs it;
  on a Doors computer set up before that, run `./Update.sh` (or
  `sudo apt install steam-devices`), then replug the controller or restart.

Found something else? Please [open an issue](https://github.com/ThomasCochran/Doors_OS/issues).

## What's in this repo

| Path | What it is |
|---|---|
| `Carpentor.sh` | The setup script that turns Ubuntu Server into Doors |
| `Update.sh` | Brings an existing Doors computer up to the newest version |
| `Porch/` | Porch, the app installer (its own [README](Porch/README.md)) |
| `assets/` | Doors and Porch logos, wallpapers (`DoorPaper/`), text banners and the fastfetch logo (`branding/`), logo drafts (`ideas/`) |
| `VERSION` | The Doors version |
| `LICENSE` | The GNU GPL v3 (Doors is GPL-3.0-or-later) |

## License

Doors OS is free software: you can redistribute it and/or modify it under the terms of the
**GNU General Public License, version 3 or (at your option) any later version**. See
[`LICENSE`](LICENSE). This covers the whole repository: Carpentor, the Doors logo and
wallpapers, and Porch (which also carries its own copy in [`Porch/LICENSE`](Porch/LICENSE)).

- The **Fluent** theme and icons that Carpentor installs are by
  [vinceliuice](https://github.com/vinceliuice), under the GNU GPL v3.
- Ubuntu, Cinnamon, Chromium and everything else Carpentor installs keep their own licenses.
