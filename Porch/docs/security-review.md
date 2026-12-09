# Security & privilege review (v0.14.0)

Roadmap: *"Review every place Porch asks for admin rights or touches files outside its
own folders."* Every write, delete, subprocess and privileged call in `src/porch` was
listed (`grep` for `unlink|rmtree|write_*|os.replace|chmod|subprocess|add_remote|remove_remote`)
and checked.

## Admin rights (polkit)
| Where | When | Who asks |
|---|---|---|
| Flatpak **system** installation | only if the person chose *Everyone on this computer* (default is per-user) | Flatpak's system helper (polkit) |
| PackageKit `InstallFiles` / `RemovePackages` | `.deb` install/remove, Debian family only, after the full-access warning | PackageKit (polkit) |

Porch never runs `sudo`, `pkexec` or `dpkg` itself.

## Files outside Porch's own folders
| Path | What | Safeguard |
|---|---|---|
| Flatpak installations | via libflatpak only | sources are added only after asking; sources added by a failed/cancelled transaction are removed |
| `~/.var/app/<id>` | deleted only if *Also delete my saved data* is ticked | strict app-ID check; refuses symlinks and anything not directly inside `~/.var/app` |
| `~/Applications/*.AppImage` | AppImage install/uninstall | **fixed in 0.14.0:** uninstall only deletes regular `.AppImage` files, never what an edited registry points at |
| `~/.local/share/applications/porch-appimage-*.desktop` | AppImage menu entries | **fixed in 0.14.0:** only files with that prefix in that folder; values sanitised against line-break injection |
| `~/.local/share/applications/io.github.darktardigrade.Porch.desktop`, icons, `mimeapps.list` | `porch integrate` | only when the person runs it; `--undo` removes them |
| `~/Desktop/<app>.desktop` | optional desktop shortcut | only when ticked; copies Flatpak's own exported file |

## Porch's own folders
`~/.cache/porch` (peek installation, downloaded `.flatpakref` files), `~/.local/share/porch`
(registry, AppImage icons), `~/.config/porch/settings.json`, `~/.local/state/porch/porch.log`.
Registry and settings are written atomically.

## Untrusted input
- Downloaded files are parsed, never executed, during inspection (`squashfs.py`, `deb.py`,
  `bundle.py`, `windows.py`). **Fixed in 0.14.0:** malformed SquashFS images can no longer
  raise low-level exceptions (300-case corruption test).
- **Fixed in the 1.0.0 second review:** SquashFS decompression is limited to the format's block
  sizes (no decompression bombs); the AppImage's own version string can no longer steer
  where the file is installed; large files are memory-mapped, not loaded.
- `.flatpakref` downloads: only `http(s)` URLs ending in `.flatpakref`, max 1 MB, content checked.
  Icons are fetched over `http(s)` only, max 32 MB.
- A link is treated as Flathub (name, details, verified badge) only when its host is
  `flathub.org` or a subdomain over https, never because the text appears in the link.
- Bundles and refs are verified by libflatpak with the GPG key they carry; unsigned
  bundles get a warning page.
