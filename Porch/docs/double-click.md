# Opening app files with a double-click

Porch ships `io.github.darktardigrade.Porch.desktop` with

```
MimeType=application/vnd.flatpak.ref;application/vnd.flatpak;
Exec=porch %U
```

so file managers offer Porch for `.flatpakref` and `.flatpak` files.

## Make Porch the default (per user)

```sh
porch integrate              # installs the launcher + xdg-mime default
PYTHONPATH=src python3 -m porch integrate   # same thing, from a source checkout
porch integrate --undo       # remove the launcher again
```

By hand:

```sh
cp io.github.darktardigrade.Porch.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications
xdg-mime default io.github.darktardigrade.Porch.desktop \
    application/vnd.flatpak.ref application/vnd.flatpak
xdg-mime query default application/vnd.flatpak.ref   # → io.github.darktardigrade.Porch.desktop
```

Distribution packages (v0.13.0) install the desktop file system-wide; Doors OS
will set Porch as the default in `/usr/share/applications/mimeapps.list`.

## What the file manager passes

Files/Nemo/Dolphin pass `file://` URIs (`%U`). Porch is a `Gio.Application`
with `HANDLES_OPEN`, so each URI becomes a `Gio.File` and opens its own
wizard window. Non-local URIs (e.g. a link dragged from a browser) get a
friendly "Porch can only open files that are on this computer" page.

## Manual test checklist (needs real desktops / VMs)

| File manager | Desktop | `.flatpakref` | `.flatpak` (unsigned) | Notes |
|---|---|---|---|---|
| Files (Nautilus) | GNOME / Zorin | ☐ | ☐ | |
| Nemo | Cinnamon / Mint | ☐ | ☐ | |
| Dolphin | KDE Plasma | ☐ | ☐ | |

For each: download a `.flatpakref` from flathub.org, double-click it, and check
that Porch opens (not GNOME Software/Discover/Mint Software Manager), that the
wizard shows the right app, and that the unsigned warning appears for bundles.
