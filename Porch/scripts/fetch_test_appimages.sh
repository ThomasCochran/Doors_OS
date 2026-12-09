#!/usr/bin/env bash
# Download real AppImages used by optional tests into tests/fixtures/downloads/.
# They are only READ by the tests (never executed). Not committed (see .gitignore).
set -euo pipefail
cd "$(dirname "$0")/../tests/fixtures/downloads"
url=https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
[[ -f appimagetool-x86_64.AppImage ]] || curl -sSfL -m 300 -o appimagetool-x86_64.AppImage "$url"
ls -la
