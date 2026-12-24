"""Mac only: opens the real menu bar item for two seconds. Run by hand: packaging/.venv/bin/python packaging/check_menu.py"""
import sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import desktop
import AppKit
from PyObjCTools import AppHelper

opened, stopped = [], []
desktop.webbrowser.open = opened.append


class Stub:
    thread = threading.Thread(target=threading.Event().wait, daemon=True)
    def stop(self): stopped.append(1)


def drive():
    app = AppKit.NSApplication.sharedApplication(); d = app.delegate()
    d.applicationShouldHandleReopen_hasVisibleWindows_(app, False)
    d.open_(None)
    assert app.activationPolicy() == AppKit.NSApplicationActivationPolicyAccessory
    assert opened == ["http://x"] * 2, opened
    reply = d.applicationShouldTerminate_(app)
    assert reply == AppKit.NSTerminateNow and stopped == [1]
    print("menu bar item, reopen and quit work", flush=True)
    app.stop_(None); app.postEvent_atStart_(AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(AppKit.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0), True)


Stub.thread.start()
AppHelper.callLater(1.5, drive)
desktop.menu_mac("http://x", Stub())
