# Release checklist: v1.0.0

🤖 = done/checked automatically · 🙋 = needs you

- 🤖 Version 1.0.0 in `src/porch/__init__.py`, `pyproject.toml`, `meson.build`, metainfo
  (`type="stable"`), AUR `PKGBUILD` + `.SRCINFO`, `packaging/debian/changelog`, `CHANGELOG.md`
- 🤖 `./scripts/smoke_test.sh` all green (lint, unit, GUI, live Flathub, real installs,
  Meson, `.deb`, AppStream, `makepkg`, performance)
- 🤖 The release workflow marks only `v0.*` tags as prereleases, so `v1.0.0` becomes a normal release
- 🙋 Run [`test-checklist.md`](test-checklist.md) on Mint, Zorin, Ubuntu (and Fedora) VMs
- 🙋 Take screenshots on a real desktop into `docs/screenshots/` (Broadway can't render text)
- 🙋 Record a short demo video: double-click a `.flatpakref` → permissions → install → launch
- 🙋 Commit, then tag and push: `git tag -s v1.0.0 -m "Porch 1.0.0" && git push origin v1.0.0`
- 🙋 Check the GitHub release notes, attach the `.deb`
- 🙋 Upload to the PPA (`debuild -S` + `dput`) and publish the AUR package (`.SRCINFO` is ready)
- 🙋 Pin the repository on your GitHub profile
- 🙋 Post the announcements and send the emails in [`announcements/1.0.md`](announcements/1.0.md)
