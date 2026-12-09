# Decision 0003 — Should Porch itself be on Flathub?

**Status:** decided: **after 1.0** (v0.13.0)

## The problem

Porch's job is to change the system: add Flatpak remotes, install and remove apps in
the user's and system installations, write menu entries for AppImages, call PackageKit.
A Flathub app runs in a sandbox, so Porch would need:

| Need | Flatpak permission | Flathub review |
|---|---|---|
| Manage the user's Flatpak installation | `--filesystem=~/.local/share/flatpak` + talk to `org.freedesktop.Flatpak` (or run `flatpak-spawn --host`) | effectively a **sandbox escape**, needs a strong justification |
| System installation | `--system-talk-name=org.freedesktop.Flatpak.SystemHelper` | same |
| AppImages in `~/Applications`, menu entries | `--filesystem=~/Applications`, `--filesystem=xdg-data/applications` | acceptable |
| PackageKit for `.deb` | `--system-talk-name=org.freedesktop.PackageKit` | acceptable |
| Default handler for downloads | host-side `xdg-mime` | not possible from inside the sandbox |

GNOME Software and KDE Discover avoid this by being distribution packages. Warehouse
(io.github.flattool.Warehouse) shows that Flatpak-management apps *can* be accepted with
`--talk-name=org.freedesktop.Flatpak`, but Porch also handles AppImages and `.deb`
files and needs to become the system's default handler.

## Decision

Ship Porch as **distribution packages** (`.deb`/PPA for Mint, Zorin and Ubuntu, AUR for Arch and
CachyOS, preinstalled on Doors OS) for 1.0. Revisit Flathub after 1.0 with a reduced
"Flatpak-only" mode that would be easier to justify, where Porch shells out through
`flatpak-spawn --host` for the parts that need the host.

## Consequences

- Porch can't be found by searching Flathub for now; the README and announcement point to
  the PPA/AUR/.deb.
- No sandbox-escape permission has to be defended in Flathub review before Porch is proven.
