"""Starts the downloadable app when you sign in to the computer. Off until you turn it on in Setup."""
import plistlib
import sys
from pathlib import Path
from . import config

LABEL = "in.jobagent.desktop" + config.MARK.replace(" ", "-")
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def available() -> bool:
    return config.PACKAGED and sys.platform in ("darwin", "win32")


def is_on() -> bool:
    if not available():
        return False
    if sys.platform == "darwin":
        return PLIST.exists()
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return bool(winreg.QueryValueEx(k, "Job Agent")[0])
    except OSError:
        return False


def turn(on: bool):
    if not available():
        return
    if sys.platform == "darwin":
        if not on:
            PLIST.unlink(missing_ok=True)
            return
        # Opened straight from the download, macOS runs a copy at a temporary address that is gone next time.
        if "/AppTranslocation/" in sys.executable or sys.executable.startswith("/Volumes/"):
            raise ValueError("Move Job Agent to your Applications folder first, then open it from there.")
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        PLIST.write_bytes(plistlib.dumps({"Label": LABEL, "ProgramArguments": [sys.executable, "--quiet"], "RunAtLoad": True,
                                          "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": 30}))
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if on:
            winreg.SetValueEx(k, "Job Agent", 0, winreg.REG_SZ, f'"{sys.executable}" --quiet')
        else:
            try:
                winreg.DeleteValue(k, "Job Agent")
            except FileNotFoundError:
                pass
