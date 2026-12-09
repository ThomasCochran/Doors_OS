# Code review notes (1.0.0, before release)

A self-review of everything in `src/porch`, done before the first public release so the
code is in good shape for outside reviewers. It covers which measures were used, what
each one found, and what changed.

## The measures

| # | Measure | How it was checked |
|---|---|---|
| 1 | **Correctness**: does it do what it says? | read every module; real-library tests for anything a fake stood in for |
| 2 | **One job per file**: can you say what a file is for in one sentence? | read each module's docstring against its contents |
| 3 | **Function size**: can you follow a function without scrolling back? | McCabe complexity ≤ 12 (`ruff --select C901`) |
| 4 | **Duplication**: is each rule written once? | read for copy-paste; grep for repeated blocks |
| 5 | **Names and types**: do names say what things are? | look for vague names, plain strings used as states, wrong type hints |
| 6 | **Comments and docstrings**: are they true? | compare every docstring and comment with the code under it |
| 7 | **Dead code**: is anything unused? | script: top-level names nobody references; legacy aliases |
| 8 | **Messages**: are the words people see written once, clearly, with counts done right? | read every message in the code; look for hand-made plurals and strings glued together with `+` |
| 9 | **Repository tidiness**: does every file need to exist, and is it where you'd look? | list every file outside `src/` and `tests/` |
| 10 | **Tests test what they claim** | read test names against their assertions; check fakes match the real classes |

## Results

| Measure | Before | After |
|---|---|---|
| Real bugs found | — | 3, all fixed with tests (below) |
| Functions over complexity 12 | 6 (worst: 24) | 1 (15, kept on purpose, see below) |
| Unused code | 5 names + 2 legacy aliases | 0 |
| Extra lint warnings (unused arguments, list building) | 12 | 0 |
| Lines of code in `src/porch` | 8,092 | 8,035 |
| Tests | 711 | 717 |

### 1. Correctness: three real bugs

1. **`porch cleanup` and the "Remove Them" button crashed.** Both called
   `FlatpakInstaller.remove_refs()`, which didn't exist. The tests passed because the
   test fakes had that method and the real class didn't. Added the method, a test against
   real libflatpak (`tests/live/test_live_install.py`), and
   `tests/gui/test_fakes_match_real_classes.py` so fakes can't drift from the real class again.
2. **Wrong FUSE package on Ubuntu 22.04 and Mint 21.** Porch told people to
   `apt install libfuse2t64`, a package that only exists from Ubuntu 24.04 / Debian 13. It now
   reads the Ubuntu codename (Mint and Zorin set `UBUNTU_CODENAME` too). The old test had the
   wrong answer written into it; it now covers Mint 21/22, Zorin 18, Ubuntu 22.04/26.04 and
   Debian 12/13.
3. **Uninstalling left a dead shortcut on the desktop.** `remove_desktop_shortcut()` existed
   but nothing called it. Flatpak and AppImage uninstalls now remove the shortcut, and only
   one that Porch made, recognised by the `X-Flatpak=` / `X-Porch-AppId=` line inside it.

### 2. One job per file

| File | Problem | Now |
|---|---|---|
| `cli.py` (729 lines) | argument parsing, commands *and* all the text formatting | `cli.py` (commands) + `cli_output.py` (reports, plans, progress bar, questions) |
| `gui/window.py` (663) | install window + error screen + "already installed" screen | `window.py` + `gui/status_views.py` |
| `gui/installed_view.py` (474) | app list window + the whole uninstall wizard | `installed_view.py` + `gui/uninstall_wizard.py` |
| helpers in odd places | `label()` lived in `pages.py`, `scrolled()` in `wizard.py`, `app_icon()` in the list view, so every window imported pages it didn't use | `gui/widgets.py` |

Kept as is: `permissions.py` (607 lines) is mostly the wording tables, and the rules sit
next to the words they choose, which is easier to review together. `appimage.py` is one
format end to end (read → FUSE → install → uninstall).

### 3. Function size

| Function | Was | Now | How |
|---|---|---|---|
| `FlatpakInstaller._run` | 24 | 2 | six nested signal handlers → `_TransactionRun` class, one method per signal; progress maths → `progress_info()` |
| `read_appimage` | 19 | 5 | `_read_desktop_entry`, `_read_metainfo`, `_read_icon` |
| `translate_filesystem` | 19 | 12 | lookup tables (`WIDE_ACCESS`, `XDG_DIRS`), `_translate_runtime_socket` |
| `inspect_ref` | 17 | 10 | `_attempt()` turns errors into warnings; one helper per lookup |
| `cmd_install` | 16 | 5 (+ `install_flatpak` 8) | `install_flatpak`, `_flatpak_action`, `_run_transaction` |
| `InstallWindow.load_report` | 12, two parallel `if deb / elif appimage` chains | 8 | one `_prepare_deb/_appimage/_flatpak` method per file type |

Left alone: `translate` (15) is a flat list of "for each permission type, translate it";
splitting it would only hide that list.

### 4. Duplication

- File-reading errors ("can't find / is a folder / not allowed") were copied into 6
  modules → one `errors.reading(path)` context manager.
- "Use the error if Porch can explain it, else wrap it" was written out 6 times →
  `errors.as_porch_error()`.
- The Ctrl+C-to-cancel transaction block in `install` and `remove` → `_run_transaction()`.
- `lambda f, t: printer(ProgressInfo(f, t))` ×4 → `ProgressPrinter.simple`.
- `"path" if installer.path else installer.scope` ×2 → `FlatpakInstaller.scope_key`.
- The Flathub link format was hard-coded in the CLI → reuses `flathub_ref_url()`.

### 5. Names and types

- "Already installed?" states were plain strings (`"older-file"` …) compared in three
  files; a typo would silently never match → `InstallStatus` enum.
- `appimage_progress` was also used for `.deb` files → `simple_progress`.
- `"system"` literal next to the `SYSTEM` constant → the constant.
- `inspector or (lambda p: inspect_file(p))` → `inspector or inspect_file`.
- `AlreadyInstalledView` reached into the window's private methods → takes `on_open` /
  `on_update` callbacks, like `WindowsHelpView` already did.
- `main()` kept a hand-written set of command names next to the parser → read from the parser.

### 6. Comments and docstrings

- `pages.py` said "The five pages" (there are eight).
- `load_source()` said it returns "a FlatpakRef or a FlatpakBundle" (it returns five types).
- `meson.build` said the module list was "Generated" (it was hand-written). There's now a
  test that checks it.

### 7. Dead code

Removed: `permissions._lower`, `pages.CATEGORY_ICONS`, `deb.MIME_TYPE`,
`squashfs.METADATA_SIZE`, the `StartWindow` shim "kept for older callers" (there were none
outside the tests), the `install_flatpakref` alias, a duplicate `try/except` and unused
imports in `preflight.flathub_configured`.

### 8. Messages

- **Hand-made plurals**, done three different ways in 7 places
  (`f"{n} app{'s' if n != 1 else ''}"`, `'s' if rest > 1`, and "shared part(s)", which
  printed "1 shared part(s) aren't used…") → one `plural(count, "app")` helper in
  `core/units.py`.
- **Folder permissions** repeated the folder name in two places per entry (`("Downloads
  folder", "your Downloads folder")`) → stored once; "Can see" / "Can see and change" is
  picked in one place.
- **Messages glued with `+`** (`"This app also needs: " + ", ".join(…) + ". Other apps…"`,
  `"  " + "…"`) → single f-strings.

### 9. Repository tidiness

| File | Why it went | Now |
|---|---|---|
| `scripts/set-default-handler.sh` | only ran `porch integrate` | docs say `porch integrate` |
| `docs/vm-test-plan.md` | a second test checklist next to `docs/test-checklist.md` | merged in as part 2 |
| `docs/beta/`, `docs/design/`, `docs/name-check.md`, `docs/wording-review.md` | beta-era notes mixed in with current docs | `docs/history/`; triage guide updated for after 1.0 → `docs/triage.md` |
| (missing) | no way in to 20 docs | `docs/README.md` index; "Where things go" table in `architecture.md` |

### 10. Tests test what they claim

- New: fakes must match `FlatpakInstaller` (names *and* parameters). It immediately caught
  two more fakes whose `install()` didn't accept `reinstall=`.
- New: `meson.build` must list every module (`tests/test_packaging.py`); a module missing
  from it is silently left out of the installed package.
- New: `plural()` (`tests/test_metadata_and_appstream.py`).
- New: desktop shortcuts are removed on uninstall, only when Porch made them, never through
  a symlink (`tests/test_shortcuts.py`).
- Fixed: the FUSE test's wrong expectation (see 1).

## Second review (2026-11-14)

A fresh read of every module in `src/porch`, looking for what the first review's measures
don't catch: what a hostile or merely unusual file can make Porch do, and what happens on
the distributions Porch is for but was never run on.

| Area | Found | Fix | Test |
|---|---|---|---|
| Trust | `"flathub.org" in url` decided whether a link is Flathub, so `https://example.com/flathub.org/` got Flathub's name, app details and verified badge | `is_flathub_url()` checks scheme and host; also used for "is Flathub set up?" | `test_flatpakref.py`, `test_preflight.py` |
| Files | AppImage version from the file used unchecked in the installed file name (`../` worked) | `_safe_filename()` cleans both parts | `test_version_cannot_move_the_installed_file` |
| Memory | SquashFS blocks were decompressed without a limit (a few kB → GBs) | every codec takes a limit; block size checked against the format's 1 MiB | `test_decompression_is_bounded`, `test_absurd_block_size_is_refused` |
| Memory | AppImages, bundles and `.deb`s were read whole into memory | `mmap` / `GLib.MappedFile`; `.deb`: only the control member | `test_read_deb_skips_the_packaged_files` |
| Network | `http_get()` would open `file://` and had no size limit | http(s) only, 32 MB cap | `test_http_get_only_fetches_web_addresses` |
| Distros | zstd `.deb`s unreadable before Python 3.14 (Mint 22, Ubuntu 24.04) | `_unzstd()` falls back to `zstandard` or the `zstd` program | `test_zstd_deb_on_python_without_zstd` |
| Distros | wrong FUSE package on LMDE | reads `DEBIAN_CODENAME` | `test_fuse_fix_command` |
| GUI | install and lookup warnings collected but never displayed | Finished and Welcome pages show them | `test_warnings_are_shown_when_finished` |
| GUI | text with `<`, `>`, `&` shown through markup-parsing widgets came out empty | `use_markup=False` or escaped | `test_deb_flow` |
| GUI | *Open* offered for an installed `.deb` (always failed) | hidden | `test_installed_deb_has_no_open_button` |
| Data | wrong-shaped JSON in the registry or settings crashed | shape checked | `test_odd_json_files_never_crash` |
| Wording | `~/.ssh`, `~/.gnupg`, `~/.var/app`, Flatpak overrides, autostart, `/home` rated medium | `SENSITIVE_HOME` table, high risk | `test_filesystems` |

Not changed, worth knowing:

- The size estimate on the summary page runs a dry-run in Porch's private installation, where
  no runtime is installed, so its disk-space check can refuse an app whose runtime you
  already have when the disk is nearly full. The summary then shows the app's own size.
- A D-Bus permission given as a wildcard (`org.freedesktop.*`) is rated medium even though
  it covers high-risk names such as `org.freedesktop.Flatpak`.
- A bundle counts as "signed" when it carries GPG keys. That is libflatpak's own rule; it
  says the file is intact, not who made it.

## Known and accepted

- `render_plan()` uses Flatpak's own words (`install`, `runtime`) in the per-item list, so it
  matches what the `flatpak` command prints.
- `appimage.py` (563 lines) and `permissions.py` (607 lines) are the largest files; each is
  one subject end to end, so they stay whole.
