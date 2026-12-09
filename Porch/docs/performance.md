# Startup time & memory (v0.14.0)

Measured with `scripts/perf_check.py` (best of 3 for the CLI; GUI under GTK Broadway) on
CachyOS, Python 3.14, GTK 4.22, libadwaita 1.9:

| Measure | Result | Budget |
|---|---|---|
| `porch --version` | 0.064 s | 1.0 s |
| GUI imported + wizard for Firefox shown | 0.27 s | 3.0 s |
| Peak memory (RSS) of that GUI process | 103 MB | 250 MB |

Why it's quick: GTK/libflatpak are only imported when needed (`porch.core` parsers are pure
Python), Flathub lookups and the size estimate run in background threads while the
Welcome page is already showing. The smoke test fails if a budget is exceeded.
