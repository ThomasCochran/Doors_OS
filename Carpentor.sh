#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Carpentor: turns a fresh Ubuntu Server (26.04 LTS) into Doors OS.
#
#   sudo apt install git
#   git clone <this repo> && cd Doors_OS
#   ./Carpentor.sh
#
# Run it as your normal user (not root); it asks for your password once.
# It sets up the desktop step by step and then installs Porch.
# Safe to run again: every step checks or overwrites its own files.
#
# Options:
#   --dark        start in dark mode (default: light; switch any time with
#                 "Dark Mode" / "Light Mode" in the menu, or doors-mode dark|light)
#   --no-reboot   don't offer to reboot at the end
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS="$REPO/assets"
LOG=/var/log/carpentor.log
DARK=0
OFFER_REBOOT=1

for arg in "$@"; do
  case "$arg" in
    --dark) DARK=1 ;;
    --no-reboot) OFFER_REBOOT=0 ;;
    -h|--help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)"; exit 1 ;;
  esac
done

# ── helpers ──────────────────────────────────────────────────────────────
step() { printf '\n\033[1;34m══ %s\033[0m\n' "$1"; }
info() { printf '   %s\n' "$1"; }
warn() { printf '\033[1;33m   ! %s\033[0m\n' "$1"; }
die()  { printf '\033[1;31m✘ %s\033[0m\n' "$1" >&2; exit 1; }
apt_get() {
  sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a \
    apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"
}
# write_file MODE PATH: write stdin to a system file (creates parent folders).
write_file() { sudo mkdir -p "$(dirname "$2")"; sudo tee "$2" >/dev/null; sudo chmod "$1" "$2"; }
trap 'die "Carpentor stopped at line $LINENO. See $LOG"' ERR

# ── preflight ────────────────────────────────────────────────────────────
[[ $EUID -ne 0 ]] || die "Run Carpentor as your normal user, not with sudo. It asks for the password itself."
[[ -r /etc/os-release ]] && . /etc/os-release
# Once Doors is set up, /etc/os-release says Doors OS (step 10); Ubuntu's own copy is kept
# next to it, so a second run (Update.sh) still checks the Ubuntu release underneath.
if [[ "${ID:-}" == doors && -r /usr/lib/os-release.ubuntu ]]; then
  . /usr/lib/os-release.ubuntu
fi
[[ "${ID:-}" == ubuntu ]] || die "Carpentor is made for Ubuntu Server (found: ${PRETTY_NAME:-unknown})."
[[ "${VERSION_ID:-}" == 26.04 ]] || warn "Made for Ubuntu 26.04; you have ${VERSION_ID:-?}. Carrying on anyway."
[[ -d "$ASSETS/DoorPaper" && -d "$ASSETS/branding" ]] || die "Can't find $ASSETS/DoorPaper. Run Carpentor from inside the Doors_OS repo."

echo "Carpentor will turn this Ubuntu Server into Doors OS. Your password is needed for system changes."
sudo -v
# Keep sudo alive until Carpentor finishes.
( while kill -0 $$ 2>/dev/null; do sudo -n true; sleep 50; done ) 2>/dev/null &
sudo touch "$LOG"
exec > >(sudo tee -a "$LOG") 2>&1
echo "── Carpentor run $(date -Is) by $USER, repo $REPO"

# ── 1. Base setup ────────────────────────────────────────────────────────
step "1. Base setup: updates, Cinnamon desktop, login screen, networking"
apt_get update
apt_get full-upgrade
apt_get install cinnamon-core lightdm slick-greeter network-manager \
  dconf-cli wget unzip git gtk-update-icon-cache python3
sudo systemctl set-default graphical.target
sudo systemctl enable lightdm >/dev/null 2>&1 || true

if [[ "$(systemd-detect-virt 2>/dev/null || true)" == oracle ]]; then
  info "VirtualBox detected: installing Guest Additions (VM only, not part of Doors)"
  apt_get install virtualbox-guest-utils virtualbox-guest-x11
  sudo usermod -aG vboxsf "$USER"
fi

# ── 2. Wallpapers ────────────────────────────────────────────────────────
step "2. Wallpapers"
sudo mkdir -p /usr/share/backgrounds/doors /usr/share/gnome-background-properties
sudo find /usr/share/backgrounds/doors -mindepth 1 -delete
sudo install -m 644 "$ASSETS"/DoorPaper/* /usr/share/backgrounds/doors/
{
  echo '<?xml version="1.0"?>'
  echo '<!DOCTYPE wallpapers SYSTEM "gnome-wp-list.dtd">'
  echo '<wallpapers>'
  for f in /usr/share/backgrounds/doors/*; do
    n=$(basename "${f%.*}")
    echo "  <wallpaper deleted=\"false\"><name>$n</name><filename>$f</filename><options>zoom</options></wallpaper>"
  done
  echo '</wallpapers>'
} | write_file 644 /usr/share/gnome-background-properties/doors.xml
info "Installed $(ls /usr/share/backgrounds/doors | wc -l) wallpapers"

# Hide GNOME's stock wallpaper lists (gnome-backgrounds can't be removed: Cinnamon depends on it).
printf 'path-exclude=/usr/share/gnome-background-properties/*\npath-include=/usr/share/gnome-background-properties/doors.xml\n' \
  | write_file 644 /etc/dpkg/dpkg.cfg.d/doors-hide-gnome-backgrounds
sudo find /usr/share/gnome-background-properties -type f ! -name doors.xml -delete

# ── 3. Menu icon ─────────────────────────────────────────────────────────
step "3. Menu icon"
sudo install -D -m 644 "$ASSETS/Doors_Logo.svg" /usr/share/icons/hicolor/scalable/apps/doors-logo.svg
sudo gtk-update-icon-cache -f -q /usr/share/icons/hicolor
info "The menu applet itself is switched to the logo at first login (see step 7)"

# ── 4. Fluent theme, icons and light/dark mode ───────────────────────────
# Fluent theme + icons by vinceliuice (GPLv3): https://github.com/vinceliuice
step "4. Fluent theme and icons, light/dark mode switch"
apt_get install gnome-themes-extra
# GTK2 engine, only for old GTK2 apps; not every Ubuntu release still has it.
apt_get install gtk2-engines-murrine || warn "gtk2-engines-murrine not available; old GTK2 apps won't be themed"
# Old setups: the Windows-10 test theme/icons and the single-folder Cinnamon Spices copy of Fluent.
sudo rm -rf /usr/share/themes/Windows-10 /usr/share/icons/Windows-10 "$HOME/.themes/Fluent"
tmp=$(mktemp -d)
chmod 755 "$tmp"
git clone -q --depth 1 https://github.com/vinceliuice/Fluent-gtk-theme.git "$tmp/Fluent-gtk-theme"
git clone -q --depth 1 https://github.com/vinceliuice/Fluent-icon-theme.git "$tmp/Fluent-icon-theme"
# Run as root, both installers go system-wide: /usr/share/themes and /usr/share/icons.
(cd "$tmp/Fluent-gtk-theme" && sudo ./install.sh >/dev/null)
(cd "$tmp/Fluent-icon-theme" && sudo ./install.sh >/dev/null)
rm -rf "$tmp"
for v in Fluent Fluent-Light Fluent-Dark; do
  [[ -d /usr/share/themes/$v ]] || die "Fluent theme install failed: /usr/share/themes/$v is missing"
done
for v in Fluent Fluent-light Fluent-dark; do
  [[ -d /usr/share/icons/$v ]] || die "Fluent icon install failed: /usr/share/icons/$v is missing"
  sudo gtk-update-icon-cache -f -q "/usr/share/icons/$v" || true
done

# Fix: Fluent's gtk-3.0 CSS sets ".nemo-desktop-window { opacity: 0; }", which hides every
# desktop icon (Trash, shortcuts, selection box). Make the desktop layer visible again.
sudo sed -i '/^\.nemo-desktop-window {/,/}/ s/opacity: 0;/opacity: 1;/' /usr/share/themes/Fluent*/gtk-3.0/gtk*.css
if grep -A2 -h '^\.nemo-desktop-window {' /usr/share/themes/Fluent*/gtk-3.0/gtk*.css | grep -q 'opacity: 0;'; then
  die "Couldn't patch the Fluent desktop-icon rule (opacity still 0)"
fi
info "Patched Fluent so desktop icons stay visible"

# Doors look: white selection box (rubberband) on the desktop, readable on any wallpaper.
for css in /usr/share/themes/Fluent*/gtk-3.0/gtk*.css; do
  grep -q 'Doors: white selection box' "$css" && continue
  sudo tee -a "$css" >/dev/null <<'EOF'

/* Doors: white selection box on the desktop */
.nemo-desktop-window .rubberband,
.nemo-desktop-window rubberband {
  background-color: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.8);
}
EOF
done
info "Added the white desktop selection box to Fluent"

# doors-mode: one command sets theme, app theme, window borders, icons and the
# prefer-dark/light flag (for GTK4/libadwaita apps), then restarts the desktop icon layer.
write_file 755 /usr/local/bin/doors-mode <<'EOF'
#!/bin/bash
# Doors OS: switch between light and dark mode (installed by Carpentor).
# Usage: doors-mode light | doors-mode dark
case "$1" in
  dark)  T='Fluent-Dark';  I='Fluent-dark'; S='prefer-dark' ;;
  light) T='Fluent-Light'; I='Fluent';      S='prefer-light' ;;
  *) echo "Usage: doors-mode light | doors-mode dark" >&2; exit 1 ;;
esac
gsettings set org.cinnamon.theme name "$T"
gsettings set org.cinnamon.desktop.interface gtk-theme "$T"
gsettings set org.cinnamon.desktop.wm.preferences theme "$T"
gsettings set org.cinnamon.desktop.interface icon-theme "$I"
gsettings set org.x.apps.portal color-scheme "$S" 2>/dev/null || true
# GTK4/libadwaita apps (Porch too) may ask the GTK portal instead, which reads this one.
gsettings set org.gnome.desktop.interface color-scheme "$S" 2>/dev/null || true
# nemo-desktop only reads the theme when it starts. Quit it, wait until the old copy is
# really gone (starting too early leaves none running), then start a fresh one.
if pgrep -x nemo-desktop >/dev/null; then
  nemo-desktop -q
  for _i in $(seq 50); do pgrep -x nemo-desktop >/dev/null || break; sleep 0.2; done
  setsid nemo-desktop >/dev/null 2>&1 &
fi
EOF
for m in dark light; do
  write_file 644 "/usr/share/applications/doors-$m-mode.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=${m^} Mode
Comment=Switch Doors to ${m} mode
Exec=doors-mode $m
Icon=preferences-desktop-theme
Categories=Settings;
EOF
done
if [[ $DARK == 1 ]]; then
  DOORS_THEME=Fluent-Dark; DOORS_ICONS=Fluent-dark; DOORS_SCHEME=prefer-dark
else
  DOORS_THEME=Fluent-Light; DOORS_ICONS=Fluent; DOORS_SCHEME=prefer-light
fi
info "Default: ${DOORS_THEME#Fluent-} mode"

# ── 5. Flatpak, Flathub, Chromium ────────────────────────────────────────
step "5. Flatpak, Flathub and Chromium"
apt_get install flatpak xdg-desktop-portal xdg-desktop-portal-gtk
# Portals let Flatpak apps (Chromium) open files with the host's apps: clicking a finished
# download opens it in Porch. The XApp portal is Cinnamon's own (also carries light/dark).
apt_get install xdg-desktop-portal-xapp || warn "xdg-desktop-portal-xapp not available; using the GTK portal only"
sudo flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
sudo flatpak install -y --noninteractive flathub org.chromium.Chromium
# Game controllers for Flatpak games (Steam from Flathub): a Flatpak can't install the
# system's device rules itself, so Steam warns "install steam-devices" without them.
# steam-devices is in Ubuntu's multiverse section, which Ubuntu Server has on by default.
apt_get install steam-devices \
  || warn "steam-devices not available (is multiverse enabled?); game controllers may not work in Steam"

# ── 6. Desktop + default settings for every user ─────────────────────────
step "6. Default settings (wallpaper, theme, desktop icons, default apps)"
{
  echo "# Doors OS defaults, written by Carpentor. A user's own changes still win."
  echo '[org.cinnamon.desktop.background]'
  echo "picture-uri='file:///usr/share/backgrounds/doors/IRLD1.jpg'"
  echo
  echo '[org.cinnamon]'
  echo "favorite-apps=['org.chromium.Chromium.desktop', 'nemo.desktop', 'io.github.darktardigrade.Porch.desktop', 'cinnamon-settings.desktop', 'org.gnome.Terminal.desktop']"
  echo
  echo '[org.nemo.desktop]'
  echo 'show-desktop-icons=true'
  echo 'trash-icon-visible=true'
  echo
  echo '[org.cinnamon.theme]'
  echo "name='$DOORS_THEME'"
  echo
  echo '[org.cinnamon.desktop.interface]'
  echo "gtk-theme='$DOORS_THEME'"
  echo "icon-theme='$DOORS_ICONS'"
  echo
  echo '[org.cinnamon.desktop.wm.preferences]'
  echo "theme='$DOORS_THEME'"
  # Only if the XApp portal is installed (otherwise glib-compile-schemas would complain).
  if grep -qs 'id="org.x.apps.portal"' /usr/share/glib-2.0/schemas/*.xml; then
    echo
    echo '[org.x.apps.portal]'
    echo "color-scheme='$DOORS_SCHEME'"
  fi
  if grep -qs 'id="org.gnome.desktop.interface"' /usr/share/glib-2.0/schemas/*.xml; then
    echo
    echo '[org.gnome.desktop.interface]'
    echo "color-scheme='$DOORS_SCHEME'"
  fi
} | write_file 644 /usr/share/glib-2.0/schemas/90_doors.gschema.override
sudo glib-compile-schemas /usr/share/glib-2.0/schemas

# Desktop: Chromium shortcut and free icon placement, for new users (/etc/skel) and for you.
CHROMIUM_DESKTOP=/var/lib/flatpak/exports/share/applications/org.chromium.Chromium.desktop
NEMO_META='[desktop-monitor-0]
nemo-icon-view-keep-aligned=true
nemo-icon-view-auto-layout=false

[trash]
nemo-icon-position=85,35'
sudo install -D -m 755 "$CHROMIUM_DESKTOP" /etc/skel/Desktop/org.chromium.Chromium.desktop
echo "$NEMO_META" | write_file 644 /etc/skel/.config/nemo/desktop-metadata
install -D -m 755 "$CHROMIUM_DESKTOP" "$HOME/Desktop/org.chromium.Chromium.desktop"
if [[ ! -e "$HOME/.config/nemo/desktop-metadata" ]]; then
  mkdir -p "$HOME/.config/nemo"
  echo "$NEMO_META" > "$HOME/.config/nemo/desktop-metadata"
fi

# ── 7. First-login touches (things that only exist once Cinnamon runs) ───
step "7. First-login setup (menu logo, trusted desktop shortcuts)"
write_file 755 /usr/local/libexec/doors/doors-first-login <<'EOF'
#!/bin/bash
# Doors OS: runs once per user at their first Cinnamon login (installed by Carpentor).
marker="${XDG_CONFIG_HOME:-$HOME/.config}/doors/first-login-done"
[ -e "$marker" ] && exit 0

# Desktop shortcuts: mark trusted so Nemo doesn't warn "untrusted launcher".
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
for f in "$desktop"/*.desktop; do
  [ -e "$f" ] || continue
  chmod +x "$f"
  gio set "$f" metadata::trusted true 2>/dev/null || true
done

# Menu: Doors logo, no "Menu" text. Cinnamon writes this file shortly after login.
dir="$HOME/.config/cinnamon/spices/menu@cinnamon.org"
for _i in $(seq 60); do compgen -G "$dir/*.json" >/dev/null && break; sleep 1; done
python3 - "$dir" <<'PY' || exit 0
import glob, json, sys
done = False
for p in glob.glob(sys.argv[1] + "/*.json"):
    with open(p) as f:
        d = json.load(f)
    for key, value in (("menu-custom", True), ("menu-icon", "doors-logo"), ("menu-label", "")):
        if key in d:
            d[key]["value"] = value
            done = True
    with open(p, "w") as f:
        json.dump(d, f, indent=4)
sys.exit(0 if done else 1)
PY
# Only mark done when the menu was changed, so a failed try is retried next login.
mkdir -p "$(dirname "$marker")" && touch "$marker"
EOF
write_file 644 /etc/xdg/autostart/doors-first-login.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=Doors first-login setup
Exec=/usr/local/libexec/doors/doors-first-login
OnlyShowIn=X-Cinnamon;
NoDisplay=true
X-GNOME-Autostart-Phase=Application
EOF

# ── 8. Porch ─────────────────────────────────────────────────────────────
PORCH_SRC="$REPO/Porch"
[[ -f $PORCH_SRC/meson.build ]] || die "Can't find Porch's source under $REPO/Porch/"
step "8. Porch $(cat "$PORCH_SRC/VERSION" 2>/dev/null)"
apt_get install meson python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-flatpak-1.0 \
  xdg-utils packagekit desktop-file-utils libfuse2t64
build=$(mktemp -d)
chmod 755 "$build"
meson setup "$build/build" "$PORCH_SRC" --prefix=/usr >/dev/null
meson install -C "$build/build" --destdir "$build/destdir" >/dev/null
deb=$(python3 "$PORCH_SRC/scripts/build-deb.py" "$build/destdir" "$build/dist")
chmod 644 "$deb"
# --reinstall: Porch's version only changes when Porch/VERSION does, and apt skips a
# package whose version is already installed, so a rebuilt Porch would never go in.
apt_get install --reinstall "$deb"
rm -rf "$build"
porch --version >/dev/null 2>&1 || die "Porch was installed but 'porch --version' fails. See $LOG"
info "Installed $(porch --version)"

# Default apps for every user: Chromium for the web, Porch for app files, so clicking a
# downloaded .flatpakref, .flatpak, .AppImage, .deb, .exe or .msi (in Files, on the
# desktop or in Chromium's downloads) opens Porch.
step "9. Default apps (Chromium for web links, Porch for downloaded apps)"
porch_types=$(sed -n 's/^MimeType=//p' /usr/share/applications/io.github.darktardigrade.Porch.desktop)
# Porch handles .deb only on Debian-family systems, so its desktop file doesn't list it.
porch_types="$porch_types;application/vnd.debian.binary-package"
sudo python3 - "$porch_types" <<'PY'
import configparser, sys
path = "/etc/xdg/mimeapps.list"
cp = configparser.ConfigParser(interpolation=None)
cp.optionxform = str
cp.read(path)
if not cp.has_section("Default Applications"):
    cp.add_section("Default Applications")
d = cp["Default Applications"]
for t in ("text/html", "x-scheme-handler/http", "x-scheme-handler/https",
          "x-scheme-handler/about", "x-scheme-handler/unknown"):
    d[t] = "org.chromium.Chromium.desktop;"
for t in filter(None, sys.argv[1].split(";")):
    d[t] = "io.github.darktardigrade.Porch.desktop;"
with open(path, "w") as f:
    cp.write(f, space_around_delimiters=False)
PY

# ── 10. Doors branding ───────────────────────────────────────────────────
# The name everywhere the system says what it is: "Doors OS" instead of "Ubuntu".
# Ubuntu stays underneath (ID_LIKE=ubuntu, same codename), so apt, PPAs and release
# upgrades keep working; only the name, the banners and the logo change.
step "10. Doors branding (name, login banners, fastfetch logo, login screen)"
DOORS_VERSION=$(tr -d '[:space:]' < "$REPO/VERSION")
sudo install -D -m 644 "$ASSETS/branding/banner.txt" /usr/share/doors/banner.txt
sudo install -D -m 644 "$ASSETS/branding/banner-with-logo.txt" /usr/share/doors/banner-with-logo.txt
sudo install -D -m 644 "$ASSETS/branding/fastfetch-logo.txt" /usr/share/doors/fastfetch-logo.txt

# os-release: base-files owns /usr/lib/os-release and would put Ubuntu's back on every
# upgrade. A dpkg diversion makes base-files write its copy to os-release.ubuntu instead,
# and Doors' own file stays. (/etc/os-release is a link to /usr/lib/os-release.)
if ! dpkg-divert --list /usr/lib/os-release | grep -q os-release.ubuntu; then
  sudo dpkg-divert --quiet --local --rename --divert /usr/lib/os-release.ubuntu --add /usr/lib/os-release
fi
[[ -r /usr/lib/os-release.ubuntu ]] || die "Couldn't keep Ubuntu's os-release as /usr/lib/os-release.ubuntu"
ubuntu_field() { sed -n "s/^$1=//p" /usr/lib/os-release.ubuntu | tr -d '"' | head -n1; }
UBU_VERSION=$(ubuntu_field VERSION)
UBU_CODENAME=$(ubuntu_field VERSION_CODENAME)
write_file 644 /usr/lib/os-release <<EOF
PRETTY_NAME="Doors OS $DOORS_VERSION"
NAME="Doors OS"
VERSION_ID="$DOORS_VERSION"
VERSION="$DOORS_VERSION (based on Ubuntu $UBU_VERSION)"
VERSION_CODENAME=$UBU_CODENAME
ID=doors
ID_LIKE="ubuntu debian"
HOME_URL="https://github.com/ThomasCochran/Doors_OS"
SUPPORT_URL="https://github.com/ThomasCochran/Doors_OS"
BUG_REPORT_URL="https://github.com/ThomasCochran/Doors_OS/issues"
UBUNTU_CODENAME=$UBU_CODENAME
LOGO=doors-logo
EOF
[[ -L /etc/os-release || ! -e /etc/os-release ]] || sudo rm -f /etc/os-release
sudo ln -sfn ../usr/lib/os-release /etc/os-release
# lsb-release: keep DISTRIB_ID=Ubuntu (Ubuntu's release-upgrade tools check it), change
# only the description that people see ("Welcome to …", System Info).
sudo sed -i "s/^DISTRIB_DESCRIPTION=.*/DISTRIB_DESCRIPTION=\"Doors OS $DOORS_VERSION\"/" /etc/lsb-release

# Text login screen (before the desktop starts, or on Ctrl+Alt+F3): logo and banner.
{ cat /usr/share/doors/banner-with-logo.txt; echo; echo 'Doors OS \n \l'; echo; } \
  | write_file 644 /etc/issue
echo "Doors OS $DOORS_VERSION" | write_file 644 /etc/issue.net
# Message after a text login: the Doors banner instead of Ubuntu's header, help links and news.
write_file 755 /etc/update-motd.d/00-doors-header <<'EOF'
#!/bin/sh
# Doors OS: banner shown after a text login (installed by Carpentor).
cat /usr/share/doors/banner.txt
. /etc/os-release
printf '\nWelcome to %s (%s %s)\n' "$PRETTY_NAME" "$(uname -o)" "$(uname -r)"
EOF
for f in 00-header 10-help-text 50-motd-news; do
  if [[ -e /etc/update-motd.d/$f ]]; then sudo chmod -x "/etc/update-motd.d/$f"; fi
done
if [[ -e /etc/default/motd-news ]]; then
  sudo sed -i 's/^ENABLED=.*/ENABLED=0/' /etc/default/motd-news
fi

# fastfetch: the Doors logo next to the system info, for every user ($1 = Doors green).
apt_get install fastfetch || warn "fastfetch not available; skipping its Doors logo"
{ printf '$1'; cat /usr/share/doors/fastfetch-logo.txt; } | write_file 644 /usr/share/doors/fastfetch-logo-color.txt
write_file 644 /etc/xdg/fastfetch/config.jsonc <<'EOF'
// Doors OS: fastfetch with the Doors logo (installed by Carpentor).
// Your own ~/.config/fastfetch/config.jsonc wins over this one.
{
  "$schema": "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json",
  "logo": {
    "type": "file",
    "source": "/usr/share/doors/fastfetch-logo-color.txt",
    "color": { "1": "green" },
    "padding": { "right": 2 }
  },
  "display": { "color": { "keys": "green" } },
  "modules": [
    "title", "separator", "os", "host", "kernel", "uptime", "packages", "shell",
    "de", "wm", "theme", "icons", "terminal", "cpu", "gpu", "memory", "disk", "break", "colors"
  ]
}
EOF

# Login screen: Doors logo and wallpaper instead of Ubuntu's.
write_file 644 /etc/lightdm/slick-greeter.conf <<'EOF'
# Doors OS login screen (installed by Carpentor).
[Greeter]
background=/usr/share/backgrounds/doors/IRLD1.jpg
logo=/usr/share/icons/hicolor/scalable/apps/doors-logo.svg
theme-name=Fluent-Dark
icon-theme-name=Fluent-dark
draw-user-backgrounds=false
EOF

info "This computer now calls itself $(. /etc/os-release && echo "$PRETTY_NAME")"

# ── done ─────────────────────────────────────────────────────────────────
# Remember which Doors this computer now has, so Update.sh can tell what's new.
{
  echo "DOORS_VERSION=$DOORS_VERSION"
  echo "DOORS_COMMIT=$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "DOORS_INSTALLED=$(date -Is)"
} | write_file 644 /etc/doors-release
trap - ERR
step "Doors OS is set up"
info "Log: $LOG"
info "A full reboot is needed (Flatpak apps only get icons and menu entries after one)."
if [[ $OFFER_REBOOT == 1 ]]; then
  read -r -p "   Reboot now? [Y/n] " answer </dev/tty || answer=n
  [[ ${answer:-y} =~ ^[Yy]$ ]] && sudo systemctl reboot
fi
