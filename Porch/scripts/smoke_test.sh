#!/usr/bin/env bash
# Porch smoke test. Everything it writes stays inside this project folder:
# a fake $HOME/XDG tree lives in .smoke_home/ and is wiped on every run.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
SMOKE="$ROOT/.smoke_home"
rm -rf "$SMOKE"
mkdir -p "$SMOKE"
export XDG_CACHE_HOME="$SMOKE/cache" XDG_DATA_HOME="$SMOKE/data" XDG_CONFIG_HOME="$SMOKE/config"
export XDG_STATE_HOME="$SMOKE/state" PORCH_DESKTOP_DIR="$SMOKE/Desktop"
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPYCACHEPREFIX="$SMOKE/pycache"
export RUFF_CACHE_DIR="$SMOKE/ruff-cache"
export GSETTINGS_BACKEND=memory NO_AT_BRIDGE=1 GTK_A11Y=none
FIX="$ROOT/tests/fixtures/flatpakref"
pass=0; fail=0
step() { echo; echo "── $1"; }
ok()   { echo "   ✔ $1"; pass=$((pass+1)); }
bad()  { echo "   ✘ $1"; fail=$((fail+1)); }
check() { local name="$1"; shift; if "$@" >"$SMOKE/last.log" 2>&1; then ok "$name"; else bad "$name"; sed 's/^/     /' "$SMOKE/last.log" | tail -20; fi; }

online=0
if [[ "${PORCH_SMOKE_OFFLINE:-0}" != "1" ]] && curl -s -m 5 -o /dev/null https://flathub.org/api/v2/summary/org.gnome.Calculator; then online=1; fi

step "Lint"
if command -v ruff >/dev/null; then check "ruff check" ruff check . ; check "ruff format --check" ruff format --check . ; else echo "   (ruff not installed, skipped)"; fi

step "Unit tests"
live=0; [[ $online == 1 ]] && live=1
check "pytest" env PORCH_LIVE_TESTS=$live python3 -m pytest -q -p no:cacheprovider -W ignore::DeprecationWarning

step "GUI (headless, GTK Broadway backend)"
BROADWAY_PID=""
if command -v gtk4-broadwayd >/dev/null && python3 -c "import gi; gi.require_version('Adw','1')" 2>/dev/null; then
  export XDG_RUNTIME_DIR="$SMOKE/runtime"; mkdir -p "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
  gtk4-broadwayd --port 18091 :91 >"$SMOKE/broadway.log" 2>&1 & BROADWAY_PID=$!
  trap '[[ -n "$BROADWAY_PID" ]] && kill $BROADWAY_PID 2>/dev/null' EXIT
  sleep 1
  export GDK_BACKEND=broadway BROADWAY_DISPLAY=:91
  check "GUI tests" env PORCH_GUI_TESTS=1 python3 -m pytest -q -p no:cacheprovider -W ignore::DeprecationWarning tests/gui
  # Launch the real app for a few seconds: exit code 124 (timeout) means it stayed up.
  check "porch FILE opens the wizard" bash -c "timeout 4 python3 -m porch '$FIX/org.gnome.Calculator.flatpakref' 2>'$SMOKE/gui.err'; test \$? -eq 124 && ! grep -q Traceback '$SMOKE/gui.err'"
  check "porch (no file) opens" bash -c "timeout 3 python3 -m porch 2>'$SMOKE/gui2.err'; test \$? -eq 124 && ! grep -q Traceback '$SMOKE/gui2.err'"
  check "startup time & memory within budget" python3 scripts/perf_check.py
  unset GDK_BACKEND BROADWAY_DISPLAY
else
  echo "   (gtk4-broadwayd or libadwaita missing, GUI checks skipped)"
fi

step "Packaging (everything built inside .smoke_home/)"
if command -v meson >/dev/null; then
  check "meson setup + compile" bash -c "meson setup '$SMOKE/build' --prefix=/usr >/dev/null && meson compile -C '$SMOKE/build' >/dev/null"
  check "meson test" meson test -C "$SMOKE/build"
  check "meson install → destdir" bash -c "meson install -C '$SMOKE/build' --destdir '$SMOKE/destdir' --no-rebuild >/dev/null && test -x '$SMOKE/destdir/usr/bin/porch' && test -f '$SMOKE/destdir/usr/share/metainfo/io.github.darktardigrade.Porch.metainfo.xml'"
  check "build .deb and read it back with Porch" bash -c "python3 scripts/build-deb.py '$SMOKE/destdir' '$SMOKE/dist' >/dev/null && PORCH_FORCE_DEB=1 python3 -m porch inspect '$SMOKE/dist/porch_'*'_all.deb' | grep -q 'friendly step-by-step installer'"
fi
if command -v appstreamcli >/dev/null; then
  check "AppStream metainfo validates" appstreamcli validate --no-net data/io.github.darktardigrade.Porch.metainfo.xml
fi
if command -v makepkg >/dev/null && [[ "${PORCH_SMOKE_AUR:-1}" == 1 ]]; then
  check "AUR package builds with makepkg (not installed)" bash -c "HOME='$SMOKE' ./scripts/test-aur-build.sh '$SMOKE/aur' >/dev/null 2>&1 && ls '$SMOKE/aur/'*.pkg.tar.* >/dev/null"
fi
check "release notes for this version" bash -c "python3 scripts/release-notes.py \$(python3 -c 'import porch; print(porch.__version__)')"

step "CLI"
check "porch --version" python3 -m porch --version
check "inspect --offline" bash -c "python3 -m porch inspect --offline '$FIX/org.gnome.Calculator.flatpakref' | grep -q org.gnome.Calculator"
check "inspect bundle (offline)" bash -c "python3 -m porch inspect '$ROOT/tests/fixtures/bundle/adwaita-dark-unsigned.flatpak' | grep -q 'Adwaita-dark'"
check "integrate (sandboxed home) → default handler" bash -c "XDG_CURRENT_DESKTOP=X-Generic HOME='$SMOKE' XDG_DATA_DIRS='$SMOKE/data' python3 -m porch integrate >/dev/null && XDG_CURRENT_DESKTOP=X-Generic HOME='$SMOKE' XDG_DATA_DIRS='$SMOKE/data' xdg-mime query default application/vnd.flatpak.ref | grep -q io.github.darktardigrade.Porch.desktop"
check "--debug logs to the console and to the log file" bash -c "python3 -m porch --debug inspect --offline '$FIX/org.gnome.Calculator.flatpakref' 2>&1 >/dev/null | grep -q 'porch\[DEBUG\]' && test -s '$SMOKE/state/porch/porch.log'"
check "AppImage: install → list → remove (sandboxed home)" bash -c "python3 -c \"import sys; sys.path.insert(0, 'tests'); from squashfs_writer import fake_appimage; open('$SMOKE/Notes.AppImage','wb').write(fake_appimage({'notes.desktop': b'[Desktop Entry]\\\\nType=Application\\\\nName=Smoke Notes\\\\nExec=notes\\\\nIcon=notes\\\\n', 'notes.png': b'PNG'}))\" && HOME='$SMOKE/home' PORCH_APPIMAGE_DIR='$SMOKE/home/Applications' python3 -m porch install -y '$SMOKE/Notes.AppImage' | grep -q 'is installed' && HOME='$SMOKE/home' python3 -m porch list --installation '$SMOKE/none' | grep -q 'Smoke Notes' && HOME='$SMOKE/home' python3 -m porch remove -y appimage.notes | grep -q removed"
if [[ -f tests/fixtures/downloads/appimagetool-x86_64.AppImage ]]; then
  check "real AppImage read without running it" bash -c "python3 -m porch inspect tests/fixtures/downloads/appimagetool-x86_64.AppImage | grep -q appimagetool"
fi
check ".deb is explained and refused on non-Debian systems" bash -c "python3 -c \"import sys; sys.path.insert(0, 'tests'); from deb_builder import build_deb; open('$SMOKE/tool.deb','wb').write(build_deb())\" && if python3 -c 'import sys; sys.path.insert(0,\"src\"); from porch.core.deb import is_debian_family; sys.exit(0 if is_debian_family() else 1)'; then python3 -m porch inspect '$SMOKE/tool.deb' | grep -q example-tool; else python3 -m porch inspect '$SMOKE/tool.deb' 2>&1 | grep -q 'Debian package'; fi"
check "Windows .exe → Linux version suggested" bash -c "printf 'MZ\\x90\\x00' > '$SMOKE/SpotifySetup.exe' && python3 -m porch inspect '$SMOKE/SpotifySetup.exe' | grep -q com.spotify.Client"
check "alternatives list is valid" python3 -c "import sys; sys.path.insert(0, 'src'); from porch.core.windows import load_alternatives, validate_alternatives; p = validate_alternatives(load_alternatives()); print(p); sys.exit(1 if p else 0)"
check "app icon is a valid SVG" bash -c "python3 -c \"import xml.etree.ElementTree as E; E.parse('src/porch/data/icons/io.github.darktardigrade.Porch.svg')\""
check "bad file exits 1" bash -c "echo junk > '$SMOKE/junk.flatpakref'; python3 -m porch inspect --offline '$SMOKE/junk.flatpakref'; test \$? -eq 1"

if [[ $online == 1 ]]; then
  step "Live (read-only) Flathub checks"
  for app in org.gnome.Calculator org.mozilla.firefox org.videolan.VLC; do
    check "inspect $app" bash -c "python3 -m porch inspect '$FIX/$app.flatpakref' > '$SMOKE/$app.txt' && ! grep -q '⚠' '$SMOKE/$app.txt' && grep -q 'What this app can access' '$SMOKE/$app.txt' && ! grep -q \"doesn't recognize\" '$SMOKE/$app.txt'"
  done
  echo; sed 's/^/     /' "$SMOKE/org.gnome.Calculator.txt" | head -20

  step "Real install/remove into a private installation (.smoke_home/installation)"
  INST="$SMOKE/installation"
  sed -e 's/^Name=.*/Name=org.gtk.Gtk3theme.Adwaita-dark/' -e 's/^Branch=.*/Branch=3.22/' \
      -e 's/^IsRuntime=.*/IsRuntime=true/' -e 's/^Title=.*/Title=Adwaita dark theme/' \
      "$FIX/org.gnome.Calculator.flatpakref" > "$SMOKE/tiny.flatpakref"
  check "install --dry-run" bash -c "python3 -m porch install --installation '$INST' --dry-run -y '$SMOKE/tiny.flatpakref' | grep -q 'Dry run'"
  check "install" bash -c "python3 -m porch install --installation '$INST' -y '$SMOKE/tiny.flatpakref' | grep -q 'is installed'"
  check "install again → already installed" bash -c "python3 -m porch install --installation '$INST' -y '$SMOKE/tiny.flatpakref' | grep -q 'already installed'"
  check "remove" bash -c "python3 -m porch remove --installation '$INST' -y org.gtk.Gtk3theme.Adwaita-dark | grep -q 'was removed'"
  check "install unsigned bundle (-y)" bash -c "python3 -m porch install --installation '$INST' -y '$ROOT/tests/fixtures/bundle/adwaita-dark-unsigned.flatpak' | grep -q 'is installed'"
  check "remove bundle" bash -c "python3 -m porch remove --installation '$INST' -y org.gtk.Gtk3theme.Adwaita-dark | grep -q 'was removed'"
  check "setup-flathub (already set up after installs)" bash -c "python3 -m porch setup-flathub --installation '$INST' -y | grep -q 'already set up'"
  check "install the test app bundle" bash -c "python3 -m porch install --installation '$INST' -y '$ROOT/tests/fixtures/bundle/porch-test-app.flatpak' | grep -q 'is installed'"
  check "list shows it (name + version from its metainfo)" bash -c "python3 -m porch list --installation '$INST' | grep -q 'Porch Test App *1.0.0'"
  check "remove --delete-data" bash -c "mkdir -p '$SMOKE/home/.var/app/io.github.darktardigrade.PorchTestApp' && HOME='$SMOKE/home' python3 -m porch remove --installation '$INST' -y --delete-data io.github.darktardigrade.PorchTestApp | grep -q 'saved data' && test ! -e '$SMOKE/home/.var/app/io.github.darktardigrade.PorchTestApp'"
  check "cleanup" bash -c "python3 -m porch cleanup --installation '$INST' -y | grep -q -E 'Nothing to clean up|Freed'"
  check "remove again → friendly error" bash -c "python3 -m porch remove --installation '$INST' -y org.gtk.Gtk3theme.Adwaita-dark 2>&1 | grep -q \"isn't installed\""
else
  echo; echo "── Offline: live checks skipped"
fi

echo; echo "Smoke test: $pass passed, $fail failed"
[[ $fail == 0 ]]
