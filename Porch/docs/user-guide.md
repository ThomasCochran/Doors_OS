# Porch user guide

## Installing an app

1. **Download the app's file** from its website or from [flathub.org](https://flathub.org)
   (the "Install" button there gives you a small `.flatpakref` file).
2. **Double-click the file.** Porch opens.
   (First time? Run `porch integrate` once, or right-click the file → *Open With* → *Porch*.)
3. **Welcome**: check it's the app you expected and who made it. A blue
   *Verified developer* badge means Flathub has confirmed who publishes it.
4. **What it can access**: read the list. Orange and red items deserve a moment's
   thought: does a calculator really need your webcam?
5. **Ready to install**: shows how much will be downloaded and how much space it needs.
   Tick *Add a shortcut to the desktop* if you like. Press **Install**.
6. **Finished**: press **Launch now**, or find the app in your app menu later.

You can press **Cancel** at any point; nothing is changed until you press Install, and a
cancelled install cleans up after itself.

## Different kinds of app files

| You downloaded… | What Porch does |
|---|---|
| `.flatpakref` (most Flathub apps) | Shows details and permissions, downloads and installs it |
| `.flatpak` | The whole app in one file. Works offline. Warns you if it isn't signed |
| `.AppImage` | Warns that AppImages aren't sandboxed, puts it in `~/Applications` and your app menu |
| `.deb` | (Mint, Ubuntu, Zorin…) Warns that it gets full access, suggests the Flathub version, asks for your password |
| `.exe` / `.msi` | Windows programs: Porch suggests the Linux version or an alternative, or sets the program up for you with Bottles (Lutris for game launchers) |

## Finding new apps

Open **Porch** from your app menu and switch to the **Find Apps** tab. Type an app's name
or what you want to do ("photo editor", "music"). Porch searches Flathub, the main app
store for Linux; a ✔ next to an app means Flathub checked who publishes it. Press
**Install** and Porch shows the usual steps: what the app can access, how much space it
needs, then installs it. Apps you already have say *Installed*.

## Removing apps

Open **Porch** from your app menu (without a file). You'll see every app Porch can remove.
Search with **Ctrl+F**, press **Uninstall**. *Also delete my saved data* is off by
default: leave it off if you might install the app again. Afterwards Porch may offer to
remove "shared parts" no app needs any more, which frees space.

## Settings (menu → Preferences)

- **Install apps for**: *Just me* (no password, the default) or *Everyone on this computer*.
- **AppImage folder**: where AppImages are kept (default `~/Applications`).
- **Show advanced details**: technical names of permissions and errors.

## When something goes wrong

Porch explains problems in plain words: no internet, not enough disk space, a damaged
file. Press **Show details** for the technical text. To report a problem, run
`porch --debug <file>` in a terminal, or attach `~/.local/state/porch/porch.log`, and use
[the bug report form](https://github.com/DarkTardigrade/porch/issues/new/choose).

## Keyboard

Enter = Next · Escape = Cancel · Alt+B = Back · Ctrl+O = open a file · Ctrl+F = search ·
Ctrl+, = preferences · Ctrl+? = all shortcuts.
