#!/usr/bin/env bash
# Build the AUR package from the *local* source tree with makepkg (Arch/CachyOS only).
# Nothing is installed: the result is just a .pkg.tar.zst file under .smoke_home/aur/.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
VERSION=$(python3 -c "import sys; sys.path.insert(0,'src'); import porch; print(porch.__version__)")
WORK="${1:-$ROOT/.smoke_home/aur}"
mkdir -p "$WORK"
python3 - "$ROOT" "$WORK/porch-$VERSION.tar.gz" "$VERSION" <<'PY'
import sys, tarfile
from pathlib import Path
root, out, version = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
skip = {".smoke_home", ".pytest_tmp", ".pytest_cache", ".ruff_cache", "__pycache__",
        "downloads", ".git"}
with tarfile.open(out, "w:gz") as tar:
    for path in sorted(root.rglob("*")):
        if any(part in skip for part in path.relative_to(root).parts) or path.is_dir():
            continue
        tar.add(path, arcname=f"porch-{version}/{path.relative_to(root)}")
PY
sed "s/^pkgver=.*/pkgver=$VERSION/" packaging/aur/PKGBUILD > "$WORK/PKGBUILD"
cd "$WORK"
SRCDEST="$WORK" PKGDEST="$WORK" BUILDDIR="$WORK/build-root" LOGDEST="$WORK" \
  makepkg --force --nodeps --cleanbuild --noconfirm --skipinteg "$@" 2>&1 | tail -15
ls -la "$WORK"/*.pkg.tar.*
