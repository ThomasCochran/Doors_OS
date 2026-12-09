# Accessibility & keyboard

## Built in
- Every Porch button has a visible label or a tooltip/accessible label (checked by
  `tests/gui/test_polish.py`); risk icons carry "High risk"/"Medium risk"/"Low risk"
  labels, so colour is never the only signal.
- Every labelled button has a keyboard mnemonic (`Alt`+underlined letter), also checked by the tests.
- Wizard: **Enter** = Next (only when allowed), **Escape** = Cancel, **Alt+B** = Back.
- **Ctrl+O** open file, **Ctrl+F** search installed apps, **Ctrl+,** preferences,
  **Ctrl+W** close window, **Ctrl+Q** quit, **Ctrl+?** shortcuts window.
- Only standard libadwaita styles: no hard-coded font sizes, and the only hard-coded colour
  is the accent (Doors green `#2E9632`, in `gui/application.py`), so dark mode, large text
  and high contrast still come from the desktop settings. White on that green is about
  3.8:1: fine for the bold button labels it's used for (WCAG large/bold text, 3:1).
- Layout scrolls and wraps down to 360 px wide.

## Manual checklist (🙋 needs a person with the tools)
| Check | How | Result |
|---|---|---|
| Orca reads every wizard page in order | Super+Alt+S, Tab through each page | ☐ |
| Orca announces risk level of each permission | Permissions page | ☐ |
| Keyboard-only install, start to finish | unplug the mouse | ☐ |
| Large text (Accessibility → Large Text) | each page fits, nothing cut off | ☐ |
| High contrast (Accessibility → High Contrast) | warnings still distinguishable | ☐ |
| A non-technical person reads every screen | note every question they ask | ☐ |
