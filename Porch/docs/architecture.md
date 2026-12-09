# Architecture overview

```
                    ┌──────────────────────── porch.gui (GTK4 + libadwaita) ───────────────────────┐
 double-click ──►   │ application.py ─► window.py (install wizard) ─► pages.py, status_views.py    │
 porch FILE         │                   installed_view.py (tabs) ─► uninstall_wizard.py, store_view │
                    │ shared: wizard.py · widgets.py · dialogs.py · windows_view.py · preferences.py│
                    │   no Flatpak/PackageKit logic here; slow work runs in tasks.run_in_thread    │
                    └───────────────┬──────────────────────────────────────────────────────────────┘
 porch inspect|install|remove|…     │ calls
 (cli.py, text in cli_output.py) ───┤
                    ┌───────────────▼────────────────────── porch.core ───────────────────────────────┐
                    │ detect.load_source(path) → FlatpakRef | FlatpakBundle | AppImageInfo |           │
                    │                            DebPackage | WindowsProgram   (same small interface)  │
                    │ inspect.inspect_ref() → AppReport (details, permissions, sizes, EOL, icon)       │
                    │ permissions.py   plain-language translator      preflight.py  online/disk/state  │
                    │ installer.py     Flatpak.Transaction (+ estimate in the private peek install)    │
                    │ appimage.py + squashfs.py   deb.py + packagekit.py   windows.py   installed.py   │
                    │ registry.py (JSON)  config.py (settings)  log.py  errors.py (plain messages)     │
                    └───────────────┬───────────────────────────────────────────────────────────────────┘
                                    ▼
             libflatpak (PyGObject)   PackageKit (D-Bus)   files in ~/Applications, ~/.local/share
```

## Key ideas

- **Peek before you install.** App details and permissions come from a *private* Flatpak
  installation in `~/.cache/porch/peek-installation` (decision 0001), so looking at an app
  never changes the system. Size estimates also come from a dry run there.
- **One interface for every file type.** Each loader returns an object with `name`,
  `app_id`, `ref_string`, `source_label`, `is_bundle`/`is_appimage`/`is_deb`/`is_windows`…
  The wizard picks its pages from that.
- **Plain language at the edge.** Library errors become `PorchError(message, details)` in
  `errors.py` / `explain_*` functions; the GUI shows `message` big and `details` behind
  *Show details*.
- **Read, never run.** AppImages, bundles, `.deb` and `.exe` files are parsed by Porch's own
  readers; nothing from the downloaded file is executed during inspection.
- **Everything testable without the system.** Installers accept a path (`FlatpakInstaller(path=…)`),
  PackageKit has a swappable transport, the GUI accepts fake installers/estimators.

## Where things go

| You're changing… | Look in |
|---|---|
| what a permission is called | `core/permissions.py` (tables at the top) |
| an error message from Flatpak | `core/errors.py` (`FLATPAK_MESSAGES`) |
| what the terminal prints | `cli_output.py` |
| a wizard page | `gui/pages.py`; which pages a file gets: `InstallWindow._prepare_*` in `gui/window.py` |
| the "already installed" or error screens | `gui/status_views.py` |
| how an install runs and reports progress | `core/installer.py` (`_TransactionRun`) |
| the Find Apps tab / `porch search` | which Flathub results are shown: `core/store.py`; the tab: `gui/store_view.py` (installing opens `InstallWindow(url=…)`) |

## Tests

| Kind | Where | Runs |
|---|---|---|
| unit | `tests/*.py` | always (`pytest`) |
| GUI | `tests/gui/` | `PORCH_GUI_TESTS=1` under Broadway (`scripts/smoke_test.sh`) |
| live | `tests/live/`, `tests/gui/test_live_gui_install.py` | `PORCH_LIVE_TESTS=1`: real Flathub, private install folder |
| packaging | `scripts/smoke_test.sh`, `tests/test_packaging.py` | Meson, `.deb`, `makepkg`, AppStream; file lists complete |

Test fakes stand in for `FlatpakInstaller` in the CLI and GUI tests.
`tests/gui/test_fakes_match_real_classes.py` checks they offer nothing the real class
doesn't, because a fake with an extra method once hid a crash (`remove_refs`, 1.0.0).
