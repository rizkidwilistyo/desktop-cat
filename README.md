# Desktop Cat

A little cat that lives on your Windows desktop (and on macOS too: see
[README-mac.md](README-mac.md)). It walks along the taskbar, naps, grooms,
plays, climbs onto windows and reacts when you click it. It stays on top of other apps
and has no app window, and clicks on the empty space around it go through to whatever
is underneath.

The main version is written in Python (v0.5, with all 27 animations). It runs on the official, signed Python from python.org, so **Smart App Control
can stay on**. It uses only Python's standard library and parts of Windows itself (GDI+
for the pictures), so you don't need `pip install` or any extra packages.

## Install (one time)

1. Install Python 3.10 or newer from **https://www.python.org/downloads/windows/** (the
   "Windows installer (64-bit)").
   - Use the python.org installer. Some other Python builds (conda, Anaconda, or a Python
     bundled inside another app) are not signed, and Smart App Control blocks them.
   - The default options are fine. Keep "py launcher" ticked, because it lets you
     double-click `.pyw` files.
2. Download this repository (green **Code** button, then **Download ZIP**) and extract it into a
   folder you'll keep, for example `Documents\DesktopCat`.

## Run

Double-click **`DesktopCat.pyw`**. The cat drops onto your taskbar and a cat icon appears
in the tray. No console window opens.

If double-clicking opens the file in an editor instead, right-click `DesktopCat.pyw`,
choose **Open with → Choose another app**, and pick **Python** (the rocket icon,
"pyw.exe" / "pythonw.exe"), then tick "Always".

To have the cat start automatically, right-click the cat and turn on **Start with
Windows**. This adds an entry that runs `pythonw.exe DesktopCat.pyw` when you sign in.
If you later move the folder, turn the option off and on again.

## Things to try

| Do this | The cat... |
|---|---|
| Click it | Purrs, tilts its head or rolls over |
| Click it 4+ times quickly | Gets angry and runs off |
| Click it while it's asleep | Wakes up, a bit grumpy |
| Double-click it | Plays |
| Move the mouse back and forth over it | Gets petted and is happy |
| Drag it | Picks it up. Let go and it falls (you can even toss it) |
| Swipe the cursor fast near it | Sometimes notices, chases and pounces on the cursor |
| Drag a window it's sitting on | It rides along |
| Right-click it or the tray icon | Menu: Come here!, Play, Take a nap, toggles, Size (Tiny, Small, Medium, Large), Start with Windows, Quit |
| Left-click the tray icon | The cat comes over to your cursor |

When nobody touches it, it does its own thing at a calm pace: it mostly sits, watches,
grooms, lies down and strolls slowly. It only runs at special moments (chasing your
cursor, running off when annoyed, playing). It sleeps more when you've been away from
the PC and late at night. It hides by itself while a full-screen app (a game or video)
is in front.

Settings are saved to `%APPDATA%\DesktopCat\settings.txt`. If something goes wrong, an
`error.log` is written in the same folder. Please send that file if the cat doesn't start.

## Repository layout

- `DesktopCat.pyw`: the launcher you double-click
- `desktopcat/`: the Python program (`cat.py` behaviour, `app.py` window/tray/menu,
  `win32.py` Windows calls, `sprites.py` picture loading, `render.py` drawing).
  The macOS version shares all of that except the platform layer: `mac_app.py`
  (window, menu-bar icon, menu) and `macos.py` (screens, Dock, windows, Quartz picture
  loading), both through PyObjC
- `Start Desktop Cat.command`: macOS launcher (sets up PyObjC on first run)
- `Sprites/`: the 27 cut-out animation strips plus `anims.txt`, shared by both versions
- `tools/`: rebuilds `Sprites/` from the original sheets (`cat_<action>.jpg`, 4x4 grid):
  `pip install pillow numpy scipy`, then `python tools/build_sprites.py <sheets folder> Sprites`
- `tests/`: `sim.py` simulates an hour of the cat's behaviour and checks rendering
  (needs Pillow, runs on any OS). `smoke_win.py` drives the window code against fake
  Windows DLLs, `smoke_mac.py` does the same for the macOS code with fake PyObjC.
  `.github/workflows/mac-check.yml` runs the real macOS app on GitHub's macOS runner.
- `csharp/`: the earlier C# (.NET 8) version that builds a single `.exe`. See
  [csharp/README.md](csharp/README.md). That exe is not code-signed, so Smart App Control
  blocks it.
