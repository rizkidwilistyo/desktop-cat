"""Desktop Cat - a little cat that lives on your desktop (Windows and macOS).

Windows: double-click this file (it opens with Python's pythonw.exe, so no console window
appears). Right-click the cat or its tray icon for the menu.
macOS: start it with "Start Desktop Cat.command" (see README-mac.md). Right-click the cat
or click its menu-bar icon for the menu.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.platform == "darwin":
    from desktopcat.mac_app import main  # noqa: E402
else:
    from desktopcat.app import main  # noqa: E402

if __name__ == "__main__":
    main(__file__)
