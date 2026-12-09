# Triaging bug reports and ideas

Every new issue gets `needs-triage` (from the templates). Within a few days, replace it with:

| Label | Meaning | Rule of thumb |
|---|---|---|
| `fix-next` | goes into the next `1.0.x` patch | crashes, data loss, wrong permission text, install failures on Mint/Zorin/Ubuntu, confusing wording on a main screen |
| `later` | good idea, not now | new formats, new features, nice-to-haves (goes to the roadmap's parking lot) |
| `windows-list` | alternatives list change | anyone can fix; see docs/windows-alternatives.md |
| `wontfix` | out of scope | explain kindly why |

Weekly: go through `fix-next`. When a few fixes have piled up (or one is urgent), release
them as the next `1.0.x`: see the routine in `YOUR_ROADMAP.md`, steps 5 and 6.
