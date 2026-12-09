# `.deb` packages in Porch (advanced)

`.deb` support only appears on **Debian/Ubuntu-family** systems (Debian, Ubuntu, Mint,
Zorin, Pop!_OS, elementary…, detected from `/etc/os-release` `ID`/`ID_LIKE`). Elsewhere
Porch recognises the file and explains: *"tool.deb is a Debian package, and this
computer runs CachyOS, which can't install those. Look for “tool” on Flathub instead."*
`porch integrate` only registers the `.deb` MIME type on Debian-family systems.

## Flow

1. **Read**: Porch opens the `ar` archive and `control.tar.{gz,xz,zst}` itself: name,
   version, architecture, maintainer, dependencies, installed size, description, and
   which maintainer scripts (`preinst`, `postinst`…) will run as root.
2. **Checks**: the architecture must match `dpkg --print-architecture` (or be `all`).
3. **Warning page**: "This package gets full access to your system", with the facts above.
   It must be acknowledged.
4. **Flathub alternative**: Porch searches Flathub for the same app. If found, a
   **Use Flathub** button opens the sandboxed version in Porch instead.
5. **Install** through **PackageKit** over D-Bus (`InstallFiles`). PackageKit resolves
   dependencies and asks for the administrator password (polkit). Progress and errors
   use the same pages as Flatpak installs; common PackageKit errors (unmet dependencies,
   locked database, no permission…) are explained in plain words.
6. The package is recorded in the Porch registry → appears in **Installed Apps** →
   uninstall uses PackageKit `Resolve` + `RemovePackages` (autoremove on).

## Testing

`tests/deb_builder.py` builds real `.deb` files in Python. PackageKit is replaced by a
fake transport in tests. 🙋 A real install needs a Mint/Ubuntu VM:
`PORCH_FORCE_DEB=1` is **not** enough on a non-Debian machine, because PackageKit there
can't install `.deb` files.
