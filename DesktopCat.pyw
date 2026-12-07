"""Desktop Cat - a little cat that lives on your Windows desktop.

Double-click this file to start it (it opens with Python's pythonw.exe, so no console
window appears). Right-click the cat or its tray icon for the menu.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from desktopcat.app import main  # noqa: E402

if __name__ == "__main__":
    main(__file__)
