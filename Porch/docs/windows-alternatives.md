# Windows programs: how Porch helps, and how to improve the list

When someone double-clicks a `.exe` or `.msi`, Porch shows **"This is a Windows program"**
and offers, in this order:

1. **The Linux version** of the same app on Flathub, if there is one (Spotify, Firefox, Zoom…).
2. **Linux apps that do the same job** (Office → LibreOffice, Photoshop → GIMP/Krita…).
3. **Set it up anyway**, with an honest note: *some Windows programs work well, some don't
   work at all.* Porch does every step itself, so the person never has to open another app:
   - **Bottles** (most programs): Porch installs Bottles from Flathub if needed, makes a
     separate bottle for the program, runs its installer there (a program that needs no
     installing is copied in), and adds the Start Menu entries the installer made to the app
     menu. The program shows up in **Installed Apps**; uninstalling it deletes its bottle.
     If Bottles has never been opened, Porch opens it once for its welcome steps (it
     downloads its Windows tools) and then tries again.
   - **Lutris** (game launchers): for entries with a `lutris` script (Epic, GOG Galaxy,
     Battle.net, EA app, Ubisoft Connect, Rockstar), Porch installs Lutris if needed and
     starts that install script. Lutris downloads the launcher and sets it up with the fixes
     it needs.

   The code is in [`src/porch/core/wine.py`](../src/porch/core/wine.py); the same works in a
   terminal with `porch install --windows FILE.exe`.

Porch identifies the program from the **version info inside the `.exe`** (ProductName,
CompanyName) and from the **file name** (`Firefox Setup 131.0.exe`, `vlc-3.0.21-win64.exe`).
Version numbers and installer words like *Setup*, *Installer*, *x64* are ignored. It never
runs the file.

## Adding or fixing an entry

Everything lives in one file: [`src/porch/data/windows-alternatives.json`](../src/porch/data/windows-alternatives.json).

```json
{
  "id": "notepadpp",
  "windows_name": "Notepad++",
  "match": ["notepad++", "npp", "notepadplusplus"],
  "alternatives": [
    {"flathub": "com.github.dail8859.NotepadNext", "name": "Notepad Next",
     "why": "A Notepad++ look-alike"}
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | short unique name |
| `windows_name` | what Windows users call it |
| `match` | words found in the installer's file name or product name. Short words (≤ 4 letters) only match at the **start** of the name, longer ones anywhere |
| `native` | *(optional)* `{flathub, name}`: the same app, made for Linux |
| `alternatives` | *(optional)* list of `{flathub, name, why}`. `why` is one short, friendly sentence |
| `lutris` | *(optional)* `{slug, name}`: set it up with the Lutris install script at `https://lutris.net/games/<slug>/` instead of Bottles. For games and game launchers |

Every entry needs `native`, at least one alternative, or `lutris`. Check your change:

```sh
PYTHONPATH=src python3 -c "from porch.core.windows import *; print(validate_alternatives(load_alternatives()))"
pytest tests/test_windows.py
```

Please make sure the Flathub ID exists (`https://flathub.org/apps/<id>`). All IDs in the
shipped list were checked against Flathub's API on 2026-10-27.
