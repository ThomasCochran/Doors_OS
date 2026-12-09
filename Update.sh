#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Update: brings a computer running any older Doors OS up to the newest version.
#
#   cd Doors_OS
#   git pull            # only needed the first time: older Doors had no Update.sh
#   ./Update.sh
#
# Run it as your normal user (not root); it asks for your password once.
# What it does, beyond running Carpentor again:
#   1. downloads the newest Doors (git pull) and restarts itself if this script changed
#   2. compares it with the Doors this computer has (/etc/doors-release)
#   3. keeps your light/dark choice, then lets Carpentor redo every setup step
#      (new settings, theme, Porch, and clean-up of things older versions left behind)
#   4. updates your apps (Flatpak) and system packages, and removes leftovers
#   If Doors is already the newest version, only step 4 runs.
#
# Options:
#   --no-pull     use the files in this folder as they are (don't download)
#   --force       redo every setup step even if Doors is already up to date
#   --dark        make dark mode the default (default: keep what this computer has)
#   --light       make light mode the default
#   --no-reboot   don't offer to reboot at the end
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELF="$REPO/$(basename "${BASH_SOURCE[0]}")"
RELEASE=/etc/doors-release
LOG=/var/log/doors-update.log
PULL=1
FORCE=0
MODE=keep
OFFER_REBOOT=1

for arg in "$@"; do
  case "$arg" in
    --no-pull) PULL=0 ;;
    --force) FORCE=1 ;;
    --dark) MODE=dark ;;
    --light) MODE=light ;;
    --no-reboot) OFFER_REBOOT=0 ;;
    -h|--help) sed -n '3,23p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)"; exit 1 ;;
  esac
done

# ── helpers ──────────────────────────────────────────────────────────────
step() { printf '\n\033[1;34m══ %s\033[0m\n' "$1"; }
info() { printf '   %s\n' "$1"; }
warn() { printf '\033[1;33m   ! %s\033[0m\n' "$1"; }
die()  { printf '\033[1;31m✘ %s\033[0m\n' "$1" >&2; exit 1; }
# Read KEY from a KEY=value file (empty if the file or the key is missing).
# A missing file is normal (Doors from before /etc/doors-release): it must not count as
# an error, or set -e quietly ends Update right there.
read_key() {
  [[ -r $1 ]] || return 0
  sed -n "s/^$2=//p" "$1" | head -n1 || true
}
# Never stop without saying why (replaced by one that names the log, once there is one).
trap 'die "Update stopped at line $LINENO."' ERR

# ── preflight ────────────────────────────────────────────────────────────
[[ $EUID -ne 0 ]] || die "Run Update as your normal user, not with sudo. It asks for the password itself."
[[ -x "$REPO/Carpentor.sh" ]] || die "Can't find Carpentor.sh next to Update.sh. Run Update from inside the Doors_OS folder."
# Doors from before /etc/doors-release existed still has its settings file and doors-mode.
if [[ ! -e $RELEASE && ! -e /usr/share/glib-2.0/schemas/90_doors.gschema.override \
      && ! -e /usr/local/bin/doors-mode ]]; then
  die "Doors isn't set up on this computer yet. Run ./Carpentor.sh first."
fi

# ── 1. Download the newest Doors ─────────────────────────────────────────
step "1. Getting the newest Doors"
if [[ $PULL == 0 ]]; then
  info "Using the files in $REPO as they are (--no-pull)"
elif ! git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  warn "$REPO isn't a git copy of Doors, so Update can't download anything. Using it as it is."
else
  before=$(sha256sum "$SELF" | cut -d' ' -f1)
  head_before=$(git -C "$REPO" rev-parse HEAD)
  # Files changed by hand make git refuse to download changes to those same files.
  # Set them aside automatically (git stash: nothing is lost, they can be brought back).
  # To install hand-edited files instead, use --no-pull.
  changed=$(git -C "$REPO" status --porcelain --untracked-files=no)
  if [[ -n $changed ]]; then
    warn "These Doors files were changed by hand, so Update set the changes aside:"
    sed 's/^.. /       /' <<<"$changed"
    git -C "$REPO" stash push -q -m "Set aside by Update.sh $(date -Is)"
    info "To get them back: git -C $REPO stash pop (or keep them: ./Update.sh --no-pull)"
  fi
  # -q: git's own "Already up to date." reads like Update's verdict on Doors; it isn't.
  if ! git -C "$REPO" pull --ff-only -q; then
    if git -C "$REPO" ls-remote -q >/dev/null 2>&1; then
      die "Couldn't apply the newest Doors (git's reason is above). Fix that, or run ./Update.sh --no-pull."
    fi
    die "Couldn't reach the Doors download (no internet?). Connect and try again, or run ./Update.sh --no-pull."
  fi
  head_after=$(git -C "$REPO" rev-parse HEAD)
  if [[ $head_after == "$head_before" ]]; then
    info "No new Doors changes to download (this folder already has ${head_after:0:7})"
  else
    info "Downloaded new Doors changes (${head_before:0:7} → ${head_after:0:7})"
  fi
  if [[ $(sha256sum "$SELF" | cut -d' ' -f1) != "$before" ]]; then
    info "Update itself changed: restarting with the new version"
    exec "$SELF" --no-pull "$@"
  fi
fi

# ── 2. What's installed, what's new ──────────────────────────────────────
NEW_VERSION=$(tr -d '[:space:]' < "$REPO/VERSION")
NEW_COMMIT=$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)
OLD_VERSION=$(read_key "$RELEASE" DOORS_VERSION)
OLD_COMMIT=$(read_key "$RELEASE" DOORS_COMMIT)
info "This computer has Doors ${OLD_VERSION:-(an early version without a version record)}"
info "Newest Doors here: $NEW_VERSION (${NEW_COMMIT:0:7})"
SETUP=1
if [[ $FORCE == 0 && -n $OLD_VERSION && $OLD_VERSION == "$NEW_VERSION" \
      && $OLD_COMMIT == "$NEW_COMMIT" && $NEW_COMMIT != unknown ]]; then
  SETUP=0
  info "Doors is already up to date: only your apps and system packages will be updated."
  info "(Use --force to redo every setup step anyway.)"
fi

echo
echo "Update needs your password for system changes."
sudo -v
# Keep sudo alive until Update finishes.
( while kill -0 $$ 2>/dev/null; do sudo -n true; sleep 50; done ) 2>/dev/null &
sudo touch "$LOG"
exec > >(sudo tee -a "$LOG") 2>&1
echo "── Update run $(date -Is) by $USER: ${OLD_VERSION:-old} (${OLD_COMMIT:0:7}) → $NEW_VERSION (${NEW_COMMIT:0:7})"
trap 'die "Update stopped at line $LINENO. See $LOG (and /var/log/carpentor.log)"' ERR

# ── 3. Redo the Doors setup with the new files ───────────────────────────
if [[ $SETUP == 1 ]]; then
  step "2. Setting up the new Doors (Carpentor)"
  if [[ $MODE == keep ]]; then
    # Carpentor's --dark only sets the default for new users and new settings; keep the
    # default this computer already had, instead of quietly switching it back to light.
    if grep -qs "Fluent-Dark" /usr/share/glib-2.0/schemas/90_doors.gschema.override; then
      MODE=dark
    else
      MODE=light
    fi
    info "Keeping $MODE mode as the default"
  fi
  carpentor_args=(--no-reboot)
  [[ $MODE == dark ]] && carpentor_args+=(--dark)
  "$REPO/Carpentor.sh" "${carpentor_args[@]}" \
    || die "Carpentor couldn't finish the update. See /var/log/carpentor.log"
  # Carpentor writes /etc/doors-release itself; make sure it's there.
  [[ $(read_key "$RELEASE" DOORS_VERSION) == "$NEW_VERSION" ]] \
    || die "Carpentor finished but didn't record Doors $NEW_VERSION in $RELEASE"
else
  step "2. Doors setup is up to date (skipped)"
fi

# ── 4. Apps and system packages ──────────────────────────────────────────
step "3. Updating apps and system packages"
sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get -y update
sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get -y \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold full-upgrade
sudo DEBIAN_FRONTEND=noninteractive apt-get -y autoremove
# Apps installed for everyone (Chromium) and apps Porch installed just for you.
sudo flatpak update -y --noninteractive
flatpak update --user -y --noninteractive || warn "Couldn't update your own apps"
sudo flatpak uninstall --unused -y --noninteractive || true
flatpak uninstall --user --unused -y --noninteractive || true

# ── done ─────────────────────────────────────────────────────────────────
trap - ERR
step "Doors is up to date ($NEW_VERSION)"
info "Log: $LOG"
if [[ $SETUP == 1 || -e /var/run/reboot-required ]]; then
  info "A reboot is needed to finish the update."
  if [[ $OFFER_REBOOT == 1 ]]; then
    read -r -p "   Reboot now? [Y/n] " answer </dev/tty || answer=n
    [[ ${answer:-y} =~ ^[Yy]$ ]] && sudo systemctl reboot
  fi
fi
exit 0
