# Desktop Cat 🐱

A little cat that lives on your Windows desktop. It walks along the top of the taskbar,
naps there, grooms, yawns, stretches, plays with its ball, chases its tail, hops onto
the window you're using, and chases your mouse cursor. It has no window or taskbar
button and never takes focus. Clicks on empty space around the cat go straight
through to whatever is underneath.

## Run it

1. Copy `DesktopCat.exe` anywhere (for example `Documents\DesktopCat`).
2. Double-click it. You don't need to install .NET or anything else.
   - Because the exe isn't code-signed, Windows SmartScreen may say "Windows protected
     your PC". Click **More info** and then **Run anyway**.
3. A cat icon appears in the system tray (near the clock). Right-click it for options.

Requirements: Windows 10 (1703 or later) or Windows 11, 64-bit.

## Playing with the cat

| You do | The cat does |
|---|---|
| Click it | Purrs with a heart, does a little surprised hop, tilts its head, or rolls over |
| Click it 4+ times quickly | Gets annoyed and runs off |
| Click it while it's asleep | Wakes up, a bit grumpy |
| Double-click it | Plays with its ball |
| Move the mouse back and forth over it | Gets petted and purrs |
| Drag it | Picks it up. Let go and it falls with gravity (you can even toss it) |
| Swipe the cursor fast near it | It notices, then chases and pounces on the cursor |
| Drag a window it's sitting on | It rides along. Minimise or maximise the window and it drops down |
| Right-click it or the tray icon | Menu: Come here!, Play, Take a nap, toggles, Size (Tiny, Small, Medium, Large), Start with Windows, Quit |
| Left-click the tray icon | The cat runs over to your cursor |

When nobody touches it, it does its own thing at a calm pace: it mostly sits, watches,
grooms, lies down and strolls slowly. It only runs at special moments (chasing your
cursor, running off when annoyed, playing). It gets sleepier the longer it's been
active, sleeps more when you've been away from the PC and late at night, and wakes up
with a stretch. It hides by itself while a full-screen app (a game or video) is in front.

Settings are saved to `%APPDATA%\DesktopCat\settings.txt`. If anything goes wrong, an
`error.log` is written in the same folder.

## The art

All animation comes from the 27 sheets `cat_<action>.jpg` (4×4 grid, 16 frames each).
`Sprites/` holds the cut-out, size-matched strips the app embeds. To rebuild them after
changing a sheet:

```
pip install pillow numpy scipy
python tools/build_sprites.py <folder with the cat_*.jpg sheets> Sprites
```

To override the art without rebuilding, put a `Sprites` folder (same files as `Sprites/`)
next to `DesktopCat.exe`. All art faces right; the app mirrors it when the cat walks left.

| Sheet | What the cat does with it |
|---|---|
| idle | Sitting and breathing between activities |
| blink | Blinks during rests |
| walk / run | Walking and running along the taskbar or a window, chasing the cursor |
| sit | Sitting down after walking (played backwards to get up) |
| lie_down → sleep → wake_up | Lies down, sleeps curled up on the taskbar, wakes up |
| sleep_2 | Rolls onto its back mid-nap, then curls up again |
| stretching, yawning, grooming | Everyday activities, also after waking |
| play | Plays with its ball (also on double-click and from the menu) |
| catching_tail, catching_a_fly, bite, hunting | Playful activities; the hunting crouch is the wiggle before a pounce |
| jump | Pounces on the cursor, jumps down from windows, landing after a fall |
| climb | Leaping up onto the active window; its dangling-legs frames are used when you pick the cat up |
| happy | Click or pet it |
| head_tilt | Click reaction, and when it notices or looks up at the cursor |
| rolling_1 / rolling_2 | Click reactions, random activity |
| judging | Grumpy when you wake it with a click, sometimes at random |
| angry | When you click it too many times; then it runs off |
| hiding | Hides in its box |
| eat_drink | Eats and drinks, more often around 7–8 am, 12–1 pm and 6–7 pm |

## Building from source

You need the [.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0) on any OS:

```
cd csharp
dotnet publish -c Release -o publish
```

This writes `publish/DesktopCat.exe`, a self-contained single file of about 33 MB. It is not code-signed, so Windows Smart App Control blocks it; use the Python version on PCs with Smart App Control on.

Code map:
- `Program.cs` starts the app and stops a second copy from running.
- `PetWindow.cs` is the layered, always-on-top, click-through window. It also handles
  rendering, mouse input, the tray icon and menu, and hiding during full-screen apps.
- `Cat.cs` holds the cat's behaviour, pose transitions (stand, sit, lie), jump and fall
  physics, window climbing and cursor chasing.
- `SpriteBank.cs` and `Png.cs` load and scale the sprites (DPI-aware).
- `Native.cs` declares the Win32 calls the other files use.
