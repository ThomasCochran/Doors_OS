# Decision 0001 — Reading an app's details before its remote is added

**Status:** accepted (v0.1.0)

## Problem

A `.flatpakref` only says *where* an app lives. To show the name,
developer, description and — most importantly — permissions **before** the
user agrees to anything, Porch must read data from the app's repository.
But libflatpak normally only talks to remotes that are already configured,
and adding a remote to the user's real installation just to *look* would be
a change they never agreed to.

## Options considered

1. **Add the remote to the real installation, then remove it.** Simple, but it
   changes system state, can leave junk behind on a crash, and for
   system-wide installs it needs an admin password just to look.
2. **Flathub's web API only** (`/api/v2/appstream/<id>`, `/api/v2/summary/<id>`).
   Fast and needs nothing local, but only works for Flathub, and the
   permissions come pre-digested as JSON rather than the real metadata file.
3. **A private "peek" installation.** libflatpak can open an installation at
   any path (`Flatpak.Installation.new_for_path`). Porch keeps one in
   `~/.cache/porch/peek-installation/`, adds a temporary remote there built
   from the flatpakref's `Url` + `GPGKey`, and calls
   `fetch_remote_metadata_sync()` / `fetch_remote_ref_sync()`.

## Decision

Use **option 3** for metadata, permissions and sizes, for every source. The
GPG key from the flatpakref is used, so the data is verified exactly like a
real install would verify it. Nothing in the user's real installation
changes. It's just a cache folder, safe to delete at any time.

Use **option 2** for the friendly AppStream text (description, developer,
icon, "verified" badge) when the source is Flathub, because it's one quick
HTTPS request instead of downloading the whole AppStream catalog. For other
sources, fall back to downloading that remote's AppStream catalog into the
peek installation.

If the network is down, Porch still shows what's in the file and adds a
warning. It never crashes.

## Measured

Fetching Calculator's metadata into a fresh peek installation took ≈0.2 s and
used ≈8 MB of cache.
