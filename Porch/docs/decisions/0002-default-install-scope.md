# Decision 0002 — Default install scope: per-user

**Status:** accepted (v0.3.0)

## Options

- **System** (`/var/lib/flatpak`): apps for every account on the computer.
  Needs an administrator password (polkit) for each install and removal.
- **User** (`~/.local/share/flatpak`): apps just for the person installing.
  No password needed.

## Decision

Porch installs **per-user by default**.

- **No password prompts.** Porch's audience is people coming from Windows.
  A password prompt in the middle of "Next, Next, Finish" is confusing, and
  it trains people to type their password whenever something asks.
- **Smaller blast radius.** A bad app can't affect other accounts.
- **Runtimes aren't duplicated needlessly.** Porch calls
  `Flatpak.Transaction.add_default_dependency_sources()`, so a user install
  reuses runtimes already installed system-wide (common on Mint and Zorin,
  where Flathub is a system remote).
- **Matches Porch's own data.** The registry (v0.8.0) lives in
  `~/.local/share/porch/`, so per-user is consistent.

## Downsides, and how we handle them

- On a shared family computer, each account installs its own copy. The
  `--system` flag (and later the Settings page, v0.12.0) lets people choose
  "for everyone".
- If the user installation has no Flathub remote, the first install asks
  "Add the source Flathub?". Porch always asks, and adds it only on "yes".

## Note on refusing a new source

When the person says **no** to adding a source, libflatpak would normally
fall back to a hidden per-app "origin" source and install anyway. Porch
aborts the transaction instead, and removes any source that a failed or
cancelled transaction left behind.
