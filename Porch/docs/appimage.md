# AppImages in Porch

## What happens when you open an AppImage

1. **Read, never run.** Porch finds the SquashFS image inside the file (right after the
   ELF runtime's section headers) and reads the `.desktop` entry, icon (`.DirIcon`)
   and AppStream metainfo with its own read-only reader (`core/squashfs.py`;
   gzip, xz and zstd supported). Type 1 (ISO 9660) AppImages are recognised, but Porch
   can only show their file name.
2. **Not sandboxed.** A warning page that must be acknowledged:
   "AppImages aren't sandboxed… it can do anything you can."
3. **FUSE.** Type 2 AppImages mount themselves with FUSE. Porch checks:
   - old runtime (links `libfuse.so.2`) → is libfuse2 installed?
   - new static runtime → is `fusermount3`/`fusermount` there?

   If not, it explains, shows the distro-specific fix (`sudo apt install libfuse2t64`,
   `sudo dnf install fuse-libs`, `sudo pacman -S fuse2`…), and by default sets the app up
   to run **without FUSE** (`APPIMAGE_EXTRACT_AND_RUN=1` in the menu entry).
4. **Install** = copy to `~/Applications/` (override: `PORCH_APPIMAGE_DIR`; a setting in
   v0.12.0), make it executable, save the icon to `~/.local/share/porch/icons/`, write
   `~/.local/share/applications/porch-appimage-<id>.desktop` (Desktop Entry spec quoting),
   and record it in the Porch registry.
5. **Uninstall** (Installed Apps view or `porch remove <id>`) removes the file, the menu
   entry and the icon, and drops the registry record.

Updating: opening a newer version replaces the old file; an older version is refused.

## Manual test list (roadmap: "test with 5 popular AppImages")

| AppImage | Runtime | Result |
|---|---|---|
| appimagetool (continuous) | static, zstd | ✅ read automatically (`tests/fixtures/downloads`, via `scripts/fetch_test_appimages.sh`) |
| Kdenlive | | ☐ |
| Krita | | ☐ |
| Obsidian | | ☐ |
| LibreOffice (fresh) | | ☐ |
| Joplin | | ☐ |
