import os
import sys

SIZES = [("Tiny", 0.75), ("Small", 1.25), ("Medium", 2.0), ("Large", 3.0)]


IS_MAC = sys.platform == "darwin"


def data_dir():
    if IS_MAC:
        return os.path.expanduser("~/Library/Application Support/DesktopCat")
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DesktopCat")


class Settings:
    def __init__(self):
        self.size = 2.0               # multiplier on top of Windows display scaling
        self.chase_cursor = True      # cat sometimes notices and chases the cursor
        self.climb_windows = True     # cat may jump onto the top edge of the active window
        self.hide_in_fullscreen = True

    @staticmethod
    def path():
        return os.path.join(data_dir(), "settings.txt")

    @classmethod
    def load(cls):
        s = cls()
        try:
            with open(cls.path(), encoding="utf-8") as f:
                for line in f:
                    if "=" not in line:
                        continue
                    k, v = (x.strip() for x in line.split("=", 1))
                    if k == "size":
                        try:
                            s.size = float(v)
                        except ValueError:
                            pass
                    elif k == "chase":
                        s.chase_cursor = v == "1"
                    elif k == "climb":
                        s.climb_windows = v == "1"
                    elif k == "hideFullscreen":
                        s.hide_in_fullscreen = v == "1"
        except OSError:
            pass
        if not 0.5 <= s.size <= 5:
            s.size = 2.0
        s.size = min(s.size, 3.0)     # "Huge" was removed in v0.5
        return s

    def save(self):
        try:
            os.makedirs(data_dir(), exist_ok=True)
            with open(self.path(), "w", encoding="utf-8") as f:
                f.write("size=%r\nchase=%d\nclimb=%d\nhideFullscreen=%d\n" % (
                    self.size, self.chase_cursor, self.climb_windows, self.hide_in_fullscreen))
        except OSError:
            pass


# ---- start with Windows (HKCU Run key, runs the script with pythonw.exe) ----
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "DesktopCat"


def autostart_command(script):
    exe = sys.executable
    # make sure it is the console-less pythonw.exe
    d, base = os.path.split(exe)
    if base.lower() == "python.exe" and os.path.exists(os.path.join(d, "pythonw.exe")):
        exe = os.path.join(d, "pythonw.exe")
    return '"%s" "%s"' % (exe, os.path.abspath(script))


def get_autostart():
    if IS_MAC:
        return os.path.exists(LAUNCH_AGENT)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on, script):
    if IS_MAC:
        _set_launch_agent(on, script)
        return
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command(script))
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except OSError:
                    pass
    except OSError:
        pass


# ---- start at login on macOS (a LaunchAgent that runs the script with this Python) ----
LAUNCH_AGENT = os.path.expanduser("~/Library/LaunchAgents/com.desktopcat.pet.plist")


def _set_launch_agent(on, script):
    try:
        if not on:
            if os.path.exists(LAUNCH_AGENT):
                os.remove(LAUNCH_AGENT)
            return
        import plistlib
        os.makedirs(os.path.dirname(LAUNCH_AGENT), exist_ok=True)
        with open(LAUNCH_AGENT, "wb") as f:
            plistlib.dump({"Label": "com.desktopcat.pet",
                           "ProgramArguments": [sys.executable, os.path.abspath(script)],
                           "RunAtLoad": True,
                           "ProcessType": "Interactive"}, f)
    except OSError:
        pass
