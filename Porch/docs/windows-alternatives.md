# Windows programs: how Porch helps, and how to improve the list

When someone double-clicks a `.exe` or `.msi`, Porch shows **"This is a Windows program"**
and offers, in this order:

1. **The Linux version** of the same app on Flathub, if there is one (Spotify, Firefox, Zoom…).
2. **Linux apps that do the same job** (Office → LibreOffice, Photoshop → GIMP/Krita…).
3. **Run it with Bottles** (Wine), or **Get Bottles** from Flathub if it isn't installed,
   with an honest note: *some Windows programs work well, some don't work at all.*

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

Every entry needs `native` or at least one alternative. Check your change:

```sh
PYTHONPATH=src python3 -c "from porch.core.windows import *; print(validate_alternatives(load_alternatives()))"
pytest tests/test_windows.py
```

Please make sure the Flathub ID exists (`https://flathub.org/apps/<id>`). All IDs in the
shipped list were checked against Flathub's API on 2026-10-27.
