#!/usr/bin/env python3
"""Print the CHANGELOG.md section for one version (used for GitHub Releases)."""

import re
import sys
from pathlib import Path

version = sys.argv[1].lstrip("v")
text = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text()
match = re.search(rf"^## \[{re.escape(version)}\].*?$(.*?)(?=^## \[|\Z)", text, re.M | re.S)
if not match:
    sys.exit(f"no CHANGELOG entry for {version}")
print(match.group(1).strip())
