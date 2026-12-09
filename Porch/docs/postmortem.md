# Porch 1.0 post-mortem

## What was built
Fifteen milestones (0.1.0 → 1.0.0), each in its own folder with a smoke test that runs
everything inside the project folder:

| Phase | Versions | Result |
|---|---|---|
| Core | 0.1–0.3 | `.flatpakref` parser, metadata/AppStream reader, permission translator, Flatpak install/remove from the CLI |
| Wizard | 0.4–0.5 | GTK4/libadwaita wizard; first real install from the GUI (MVP) |
| Flatpak experience | 0.6–0.8 | double-click integration, bundles, failure handling, Installed Apps + uninstall |
| More formats | 0.9–0.11 | AppImage (own SquashFS reader), `.deb` via PackageKit, Windows `.exe` helper |
| Finish | 0.12–1.0 | polish and accessibility, Meson and packages, release candidate, stable |

Keeping `porch.core` free of GUI code paid off the most: the CLI, the tests and the wizard
all drive the same functions, so most bugs were caught without a window.

## What we learned
- **libflatpak has a hidden "origin" remote.** When a `.flatpakref` needs a new source and the
  person says *no* in `add-new-remote`, libflatpak can quietly install from a hidden origin
  remote anyway. Porch remembers the refusal and aborts the transaction in `ready`, so "no"
  really means no (0.3.0).
- **Desktop-entry quoting has its own rules.** `Exec=` arguments need Desktop Entry spec
  quoting (escape `"` `` ` `` `$` `\` inside double quotes), which is not shell quoting, and
  other values must not contain line breaks, or a crafted AppImage name could add keys
  (`quote_exec_arg`, `desktop_value`; 0.9.0 and 0.14.0).
- **Broadway screenshots don't render text.** Headless GTK under Broadway is great for
  behaviour tests (pages, buttons, mnemonics, accessible names) but useless for screenshots,
  so the AppStream screenshots still need a real desktop.
- **The tiny test runtime has no dependencies.** `org.gtk.Gtk3theme.Adwaita-dark` (≈4 KB) made
  real install tests cheap, but nothing is pulled in as a dependency when it installs, so it
  never exercised runtime handling. A purpose-built tiny test app bundle filled that gap.
- **Fakes drift.** `porch cleanup` shipped calling a method only the test fake had, so every
  test passed while the real command crashed. A test now checks each fake against the real
  class, and anything a fake stands in for gets one test against the real library too.
- **Sandbox the tests, including `HOME` and `XDG_STATE_HOME`.** Early runs created
  `~/.cache/porch` and `~/.local/state/porch` on the developer's machine (since removed).
  Every test and smoke run now uses a private home inside the project folder.

## What I'd do differently
- Start with the sandboxed test home on day one, not in 0.7.0.
- Write the security review as each feature lands, not as a release-candidate task: both
  issues it found were in AppImage code written five versions earlier.
- Get real beta testers (and a Debian-family VM) earlier. The `.deb` path and the distro
  checklist are still only verified by tests and fakes on CachyOS.
- Keep one copy of the code in Git with tags instead of a folder per version.

## Still needs a human
Real-hardware checklist runs, beta feedback, screenshots and a demo video, publishing to
PPA/AUR/GitHub, and the announcements in [`announcements/1.0.md`](announcements/1.0.md).
