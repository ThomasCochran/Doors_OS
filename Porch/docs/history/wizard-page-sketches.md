# Wizard page sketches

Drawn before the GUI code was written (roadmap v0.4.0). Every page shares the
same frame: a header bar, a scrollable page in the middle (centred, max
560 px wide so it reads well on big screens and still fits 360 px phones),
and a button bar at the bottom.

```
┌──────────────────────────────────────────────┐
│            Porch · Installing Firefox        │  ← Adw.HeaderBar + WindowTitle
├──────────────────────────────────────────────┤
│                                              │
│               (page content)                 │  ← Gtk.Stack, slides left/right
│                                              │
├──────────────────────────────────────────────┤
│ [Cancel]   Step 2 of 5 · What it can access  [Back] [Next] │
└──────────────────────────────────────────────┘
   Esc = Cancel                     Enter = Next (only when the page is ready)
```

## 1. Welcome
```
                ┌────────┐
                │  icon  │   128 px
                └────────┘
                 Firefox                      (title-1)
              by Mozilla                      (dim)
           ✔ Verified developer               (accent, only if Flathub says so)
      Fast, Private & Safe Web Browser        (title-4)
        Version 144.0 · From Flathub          (caption)
  Description, cut to ~700 characters…
  Porch will guide you through installing this app.
  Nothing is installed until you press Install.
```

## 2. What it can access
```
  What this app can access
  This app can access the internet, your Downloads folder and 3 other things.
  ⚠ This app asks for a lot of access. Only install it if you trust its developer.  (high risk only)

  Files
   ⚠ Can see and change files in your Downloads folder
  Internet
   ⚠ Can connect to the internet
  Hardware
   ⚠ Can use your webcam, microphone, and other devices     (red = high)
  ▸ Everyday things — 6 low-risk permissions most apps need  (collapsed)
```

## 3. Summary  (Next → "Install")
```
  Ready to install
  ┌ Download size ............................ 85.3 MB ┐
  │ Space needed on disk ..................... 260 MB  │
  │ Shared parts (runtimes) .. GNOME Platform 49 …     │
  └ Installed for ............ Just you (no password)  ┘
  Options
  ☐ Add a shortcut to the desktop
```

## 4. Installing  (no Back; Cancel stays)
```
                 Installing…
  [██████████████░░░░░░░░░░░░░░░]  46%
       Installing GNOME Platform (2 of 3)
            Downloading files: 120/300
```

## 5. Finished  (no Back, no Cancel; Next → "Finish")
```
                     ✔
              Firefox is ready
   You'll find it in your app menu, just like your other apps.
               ( Launch now )
```

## Error page (v0.5.0)
Big icon + one plain sentence, "Show details" expander with the technical text,
buttons: Close / Try Again.
