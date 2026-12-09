# Contributing to Porch

Thanks for helping! Porch is for people who are new to Linux, so **clear wording matters
as much as code**.

## Easy ways to help
- **Report a bug** with the form; no technical knowledge needed.
- **Improve the Windows alternatives list**: one JSON file, see
  [`docs/windows-alternatives.md`](docs/windows-alternatives.md).
- **Improve the permission wording**: `src/porch/core/permissions.py` and
  [`docs/permission-wording.md`](docs/permission-wording.md).

## Code
1. Set up: [`docs/dev-setup.md`](docs/dev-setup.md) (system PyGObject, GTK4, libadwaita, libflatpak).
2. Read [`docs/architecture.md`](docs/architecture.md). Rule #1: **no GUI code in `porch.core`,
   no Flatpak/PackageKit code in `porch.gui`.**
3. Make the change with tests. Run:
   ```sh
   ruff check . && ruff format --check .
   pytest
   ./scripts/smoke_test.sh        # GUI (headless), live Flathub, packaging
   ```
   Tests must never touch the real home folder; `tests/conftest.py` redirects HOME and the
   XDG folders. Use `FlatpakInstaller(path=tmp_path / …)` for real installs.
4. New user-facing text: plain English f-strings; use `plural(count, "app")` for counts.
5. New module: add it to `src/porch/meson.build` (a test checks).
6. Add a line to `CHANGELOG.md` under "Unreleased".

## Style
- Python 3.11+, ruff (line length 100), type hints on public functions.
- Messages: say what happens, in everyday words; every warning says what to do.
- Be kind in reviews and issues. Porch's users are beginners; so are some contributors.

By contributing you agree your work is licensed GPL-3.0-or-later.
