# Developer setup

Porch is plain Python 3.11+ on top of system libraries reached through
PyGObject. Those libraries can't come from PyPI, so install them from your
distro and give the virtual environment access to them.

## 1. System packages

| Distro | Command |
|---|---|
| Debian / Ubuntu / Mint / Zorin | `sudo apt install python3-gi gir1.2-flatpak-1.0 gir1.2-gtk-4.0 gir1.2-adw-1 python3-venv` |
| Fedora | `sudo dnf install python3-gobject flatpak-libs gtk4 libadwaita` |
| Arch / CachyOS | `sudo pacman -S python-gobject flatpak gtk4 libadwaita` |

GTK 4.10+ and libadwaita 1.4+ are required for the GUI (Ubuntu 24.04 / Mint 22 or newer).
`gtk4-broadwayd` (part of GTK 4) is used to run GUI tests headless.

## 2. Virtual environment

```sh
python3 -m venv --system-site-packages .venv   # lets the venv see PyGObject
. .venv/bin/activate                           # fish: . .venv/bin/activate.fish
pip install -e '.[dev]'
```

`--system-site-packages` matters: without it `import gi` fails inside the venv.

## 3. Everyday commands

```sh
ruff check . && ruff format .      # lint + format
pytest                             # unit tests (fast, offline)
PORCH_LIVE_TESTS=1 pytest          # also run the read-only Flathub tests
./scripts/smoke_test.sh            # everything, plus real CLI runs
python3 -m porch inspect tests/fixtures/flatpakref/org.gnome.Calculator.flatpakref
```

Without installing, prefix commands with `PYTHONPATH=src`.

## 4. Test VM

Experiments that *install* things belong in a virtual machine (Linux Mint is
the reference target). GNOME Boxes or virt-manager with a Mint ISO is enough;
take a snapshot right after first boot so you can roll back after each test.
Porch's automated tests never install anything on the machine they run on.
