# Desktop Cat on macOS

The same cat, art and behaviour as the Windows version. On a Mac it walks along the top
of the Dock (or the bottom of the screen if the Dock is hidden or on the side), floats
above your windows on every desktop (Space), and has a cat icon in the menu bar instead
of the tray. Clicks on the empty space around it go through to whatever is underneath.

Needs macOS 11 or newer and Python 3.9 or newer.

## Install (one time)

1. Install Python from **https://www.python.org/downloads/macos/** ("macOS 64-bit
   universal2 installer"). Python from Homebrew works too.
2. Unzip `DesktopCat-mac.zip` into a folder you'll keep, for example `Documents/DesktopCat`.

## Run

Open **Terminal** (Applications → Utilities → Terminal), type `bash ` (with a space after
it), drag **`Start Desktop Cat.command`** from Finder into the Terminal window, and press
Return.

The first time, it sets up a private Python environment and downloads PyObjC (the bridge
between Python and macOS). That needs internet and takes about a minute. After that the cat
drops onto your Dock and a cat icon appears in the menu bar. You can close Terminal.

You can also double-click `Start Desktop Cat.command`. Because it is a script downloaded
from the internet and not signed by an Apple developer, macOS (Gatekeeper) blocks it the
first time. To allow it: try to open it once, then go to **System Settings → Privacy &
Security**, scroll down, and click **Open Anyway** next to the message about
"Start Desktop Cat.command". (On older macOS: right-click the file → Open → Open.) Starting
it through Terminal as above avoids this step.

To have the cat start by itself when you log in, right-click the cat (or click the
menu-bar icon) and turn on **Start at login**. If you later move the folder, turn it off
and on again. macOS may show a notification that a background item was added; that's this.

## Using it

Same as on Windows: click, double-click, pet by moving the pointer back and forth over
it, drag and toss it. Right-click the cat, or click the menu-bar icon, for the menu
(Come here!, Play, Take a nap, toggles, Size, Start at login, Quit).

"Climb onto windows" lets the cat jump onto the top edge of the app in front. "Hide during
full-screen apps" keeps it off full-screen Spaces (videos, games).

Settings and `error.log` are in `~/Library/Application Support/DesktopCat/`. If the cat
doesn't start, please send that `error.log`.

## Uninstall

Turn off **Start at login**, quit the cat, then delete the folder and
`~/Library/Application Support/DesktopCat/`.
