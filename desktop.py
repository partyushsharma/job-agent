"""The downloadable app: runs the server, opens your browser, and sits in the menu bar until you quit.
Packaged by packaging/build.py. From this folder, run the server with uvicorn as README.md says."""
import json
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

PORTS = (8765, 8775, 8785, 8795)
NOT_STARTED = "Job Agent couldn't start. Restart your computer and try again."


def ours(port: int) -> bool:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/api/hello", timeout=2) as r:
            return json.load(r).get("app") == "job-agent"
    except Exception:
        return False


def free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def choose() -> tuple[int, bool]:
    """A port to use, and whether Job agent already runs there. Two copies must never send the same emails."""
    ports = (int(os.environ["PORT"]),) if os.environ.get("PORT") else PORTS
    for p in ports:
        if ours(p):
            return p, True
    for p in ports:
        if free(p):
            return p, False
    raise SystemExit(NOT_STARTED)


def keep_log(folder):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    out = logging.handlers.RotatingFileHandler(folder / "app.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    out.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[out])


class Server:
    def __init__(self, port):
        import uvicorn
        from app import main
        # No request log: Google's one-time sign-in code passes through an address.
        self.server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_config=None, access_log=False, timeout_graceful_shutdown=5))
        self.thread = threading.Thread(target=self.server.run, name="server")

    def start(self) -> bool:
        self.thread.start()
        end = time.time() + 40
        while time.time() < end and self.thread.is_alive() and not self.server.started:
            time.sleep(0.05)
        return self.server.started

    def stop(self):
        self.server.should_exit = True
        self.thread.join(15)


def menu_mac(url, server):
    import AppKit
    import Foundation
    import objc

    class JobAgentDelegate(AppKit.NSObject):
        def open_(self, _sender):
            webbrowser.open(url)

        def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
            webbrowser.open(url)                   # opening the app again while it runs
            return True

        def applicationShouldTerminate_(self, _app):
            server.stop()
            return AppKit.NSTerminateNow

        def check_(self, _timer):
            if not server.thread.is_alive():       # the server died: end too, so the Mac can start it again
                os._exit(1)

    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
    delegate = JobAgentDelegate.alloc().init()
    app.setDelegate_(delegate)
    item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
    image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_("briefcase.fill", "Job Agent")
    item.button().setImage_(image) if image else item.button().setTitle_("Jobs")
    menu = AppKit.NSMenu.alloc().init()
    for title, action, target in (("Open Job Agent", "open:", delegate), ("Quit Job Agent", "terminate:", app)):
        entry = menu.addItemWithTitle_action_keyEquivalent_(title, action, "")
        entry.setTarget_(target)
    item.setMenu_(menu)
    # Without a window, macOS would slow this app down and scheduled emails would go out late.
    busy = Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(Foundation.NSActivityUserInitiatedAllowingIdleSystemSleep, "Sends scheduled emails on time")
    timer = Foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(5.0, delegate, "check:", None, True)
    app.run()
    del busy, timer, objc


def menu_windows(url, server):
    import pystray
    from PIL import Image
    from app import config
    icon = pystray.Icon("job-agent", Image.open(config.ROOT / "tray.png"), "Job Agent", pystray.Menu(
        pystray.MenuItem("Open Job Agent", lambda: webbrowser.open(url), default=True),
        pystray.MenuItem("Quit Job Agent", lambda: icon.stop())))
    icon.run()
    server.stop()


def run():
    quiet = "--quiet" in sys.argv                  # started at sign-in: no browser window
    port, running = choose()
    url = f"http://127.0.0.1:{port}"
    if running:
        if not quiet:
            webbrowser.open(url)
        return
    os.environ["PORT"] = str(port)
    from app import config, vault
    keep_log(config.DATA)
    vault.warm()                                   # macOS may ask about the Keychain once: ask now, not in the middle of something
    server = Server(port)
    if not server.start():
        server.stop()
        raise SystemExit(NOT_STARTED)
    if not quiet:
        webbrowser.open(url)
    if "--no-menu" in sys.argv:                    # used by packaging/check.py
        server.thread.join()
    elif sys.platform == "darwin":
        menu_mac(url, server)
    elif sys.platform == "win32":
        menu_windows(url, server)
    else:
        server.thread.join()


if __name__ == "__main__":
    run()
