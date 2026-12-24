# Used by packaging/build.py. Puts Python, the server and the screens into one app.
import json, os, sys
from pathlib import Path
ROOT, OUT = Path(SPECPATH).parent, Path(os.environ["JOB_AGENT_OUT"])
VERSION = os.environ["JOB_AGENT_VERSION"]
mac = sys.platform == "darwin"
datas = [(str(OUT / "static"), "static"), (str(OUT / "release.json"), ".")] + ([] if mac else [(str(OUT / "tray.png"), ".")])
a = Analysis([str(ROOT / "desktop.py")], pathex=[str(ROOT)], datas=datas,
             hiddenimports=["app.main", "keyring.backends.macOS" if mac else "keyring.backends.Windows", *([] if mac else ["win32timezone"])],
             excludes=["pytest", "tkinter", "IPython", "numpy", "matplotlib", "PyInstaller", "setuptools", "pip"])
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="Job Agent", console=False, icon=str(OUT / ("icon.icns" if mac else "icon.ico")),
          codesign_identity=os.environ.get("SIGN_AS") or None, entitlements_file=str(ROOT / "packaging/entitlements.plist") if mac else None)
folder = COLLECT(exe, a.binaries, a.datas, name="Job Agent")
if mac:
    app = BUNDLE(folder, name="Job Agent.app", icon=str(OUT / "icon.icns"), bundle_identifier="in.jobagent.desktop", version=VERSION, info_plist={
        "CFBundleDisplayName": "Job Agent", "LSUIElement": True, "LSMinimumSystemVersion": "13.0", "NSHighResolutionCapable": True,
        "NSLocalNetworkUsageDescription": "Lets your phone show your matches and approve emails while it is on the same Wi-Fi."})
