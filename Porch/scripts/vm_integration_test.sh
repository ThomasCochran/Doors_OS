#!/usr/bin/env bash
# Roadmap v0.3.0: "Integration test in the VM: install and remove 3 real apps".
#
# This installs REAL apps into the REAL user Flatpak installation, so it only
# runs inside a throw-away virtual machine. It refuses to run otherwise.
set -euo pipefail
if [[ "${PORCH_I_AM_IN_A_VM:-}" != "yes" ]]; then
  echo "This script installs real apps. Run it only in a test VM:"
  echo "  PORCH_I_AM_IN_A_VM=yes $0"
  exit 2
fi
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src"
FIX=tests/fixtures/flatpakref
APPS=(org.gnome.Calculator org.inkscape.Inkscape org.videolan.VLC)
for app in "${APPS[@]}"; do
  echo "=== $app"
  python3 -m porch install -y "$FIX/$app.flatpakref"
  flatpak info --user "$app" >/dev/null && echo "  installed ✔"
  python3 -m porch install -y "$FIX/$app.flatpakref" | grep -q "already installed" && echo "  already-installed detection ✔"
  python3 -m porch remove -y "$app"
  ! flatpak info --user "$app" >/dev/null 2>&1 && echo "  removed ✔"
done
echo "All ${#APPS[@]} apps installed and removed."
