# Building and packaging Porch

## Meson (the real build system)

```sh
meson setup build --prefix=/usr
meson compile -C build
meson test -C build          # validates desktop file + metainfo, runs unit tests
meson install -C build       # or --destdir "$PWD/destdir" for packaging
```

Installs: Python package, `/usr/bin/porch`, desktop file, AppStream metainfo
(`data/io.github.darktardigrade.Porch.metainfo.xml`) and icons.
When adding a Python module, add it to `src/porch/meson.build`.

## Debian / Ubuntu / Mint / Zorin

- **PPA (official route):** copy `packaging/debian/` to `debian/` in a release tarball and
  run `debuild -S`, then `dput ppa:darktardigrade/porch porch_<ver>-1_source.changes`.
  Launchpad builds it for each Ubuntu series (Mint 22 = noble, Zorin 18 = noble).
- **Quick test `.deb` on any distro:**
  `meson install -C build --destdir "$PWD/destdir" && scripts/build-deb.py destdir dist/`
  (verified with Porch's own `.deb` reader and `bsdtar`; 🙋 install-tested on Mint still pending).

## Arch / CachyOS (AUR)

`packaging/aur/PKGBUILD` + `.SRCINFO`. `scripts/test-aur-build.sh` builds the package from
the local tree with `makepkg` (nothing is installed). To publish:
`git clone ssh://aur@aur.archlinux.org/porch.git`, copy both files, commit, push.

## GitHub Releases

Pushing a tag `vX.Y.Z` runs `.github/workflows/release.yml`: build, test, source tarball,
`.deb`, release notes from `CHANGELOG.md` (`scripts/release-notes.py`). `0.x` releases are
marked as pre-releases.
