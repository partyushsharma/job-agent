"""Builds the public website into dist/site and puts its address into the phone app.

  pages.py            needs packaging/release.json filled in (the Google lines may stay empty)
  pages.py --preview  made-up details and a warning on every page; changes nothing else"""
import html
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config, facts  # noqa: E402

PREVIEW = "--preview" in sys.argv
TITLES = {"index": "Job Agent: job applications from your own inbox", "privacy": "Privacy policy · Job Agent", "terms": "Terms of use · Job Agent", "delete": "Delete your data · Job Agent", "help": "Help · Job Agent"}


def main():
    f = {"site": "https://example.org", "email": "support@example.org", "developer": "Developer Name", "city": "City, India"} if PREVIEW else facts.load(google=False)
    src, out = ROOT / "site", ROOT / "dist" / ("site-preview" if PREVIEW else "site")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    mac = next(iter(sorted((ROOT / "dist").glob(f"Job-Agent-{config.VERSION}-mac-arm64.dmg"))), None)
    if mac:
        (out / "downloads").mkdir()
        shutil.copy(mac, out / "downloads" / mac.name)
    today = date.today()
    fill = {"DATE": f"{today.day} {today:%B %Y}", **{k.upper(): html.escape(v) for k, v in f.items()},
            "DOWNLOAD": f'<a class="btn" href="downloads/{mac.name}">Download for Mac</a></p><p class="note">For Macs with an Apple chip (2020 or later), macOS 13 or newer. {mac.stat().st_size / 1e6:.0f} MB.' if mac else '<span class="note">The Mac download is coming soon.</span>',
            "PLAY": f'<p class="note"><a href="https://play.google.com/store/apps/details?id=in.jobagent.app">Get the phone app on Google Play</a></p>' if "--on-play" in sys.argv else ""}
    layout = (src / "_layout.html").read_text(encoding="utf-8")
    for name, title in TITLES.items():
        page = layout.replace("{{TITLE}}", title).replace("{{BODY}}", (src / f"{name}.html").read_text(encoding="utf-8"))
        for k, v in fill.items():
            page = page.replace("{{" + k + "}}", v)
        assert "{{" not in page, (name, re.findall(r"{{\w+}}", page))
        if PREVIEW:
            page = page.replace("<body>", '<body><div class="draft">Preview with made-up contact details. Don’t publish this copy.</div>')
        (out / f"{name}.html").write_text(page, encoding="utf-8")
    shutil.copy(src / "style.css", out)
    shutil.copy(ROOT / "static/icon.svg", out)
    shutil.copy(ROOT / "store/phone-1-matches.png", out / "matches.png")
    if not PREVIEW:
        about = ROOT / "mobile/src/about.ts"
        s = about.read_text(encoding="utf-8")
        for k, v in (("SITE", f["site"]), ("EMAIL", f["email"])):
            s = re.sub(rf"(export const {k}: string = )'[^']*'", lambda m: m[1] + "'" + v.replace("'", "") + "'", s)
        about.write_text(s, encoding="utf-8")
    print("Website:", out)


if __name__ == "__main__":
    main()
