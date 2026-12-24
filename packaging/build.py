"""Builds the downloadable app into dist/. Run it with packaging/.venv (see docs/LAUNCH.md).

  build.py          for release: needs packaging/release.json filled in
  build.py --test   for trying it out: no Google client or website built in

On a Mac, set SIGN_AS="Developer ID Application: ..." and NOTARY=<notarytool profile> to sign and notarise."""
import importlib.metadata as md
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config, facts  # noqa: E402

OUT, DIST = ROOT / "build", ROOT / "dist"
MAC, TEST = sys.platform == "darwin", "--test" in sys.argv


def run(*cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def licences() -> str:
    """The notices that the bundled open-source packages ask to travel with them."""
    parts, todo, seen = [], ["fastapi", "uvicorn", "httpx", "python-multipart", "pypdf", "cryptography", "pypdfium2", "python-docx", "python-dotenv",
                             "pynacl", "segno", "keyring", "pyinstaller", *(["pyobjc-framework-Cocoa"] if MAC else ["pystray", "pillow"])], set()
    while todo:
        name = re.sub(r"[-_.]+", "-", todo.pop(0)).lower()
        if name in seen:
            continue
        seen.add(name)
        try:
            d = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        todo += [re.match(r"[\w.-]+", r)[0] for r in d.requires or [] if "extra ==" not in r]
        texts = [f.locate().read_text(errors="replace") for f in d.files or [] if re.search(r"(^|/)(licen[cs]e|copying|notice)[^/]*$", str(f), re.I) and f.locate().is_file()]
        parts.append(f"{d.metadata['Name']} {d.version}\n{'=' * 60}\n" + ("\n\n".join(texts) or f"Licence: {d.metadata.get('License-Expression') or d.metadata.get('License') or 'see the project page'}"))
    py = Path(sys.base_prefix) / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/LICENSE.txt"
    parts.append(f"Python {platform.python_version()}\n{'=' * 60}\n" + (py.read_text(errors="replace") if py.exists() else "Python Software Foundation License: https://docs.python.org/3/license.html"))
    return "Job Agent includes these open-source packages.\n\n" + "\n\n\n".join(parts)


def icon():
    src = ROOT / "mobile/assets/icon.png"
    if not MAC:
        from PIL import Image
        im = Image.open(src).convert("RGBA")
        im.save(OUT / "icon.ico", sizes=[(n, n) for n in (16, 32, 48, 64, 128, 256)])
        im.resize((64, 64)).save(OUT / "tray.png")
        return
    folder = OUT / "icon.iconset"
    folder.mkdir()
    for n in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            run("sips", "-z", n * scale, n * scale, src, "--out", folder / f"icon_{n}x{n}{'@2x' if scale == 2 else ''}.png", stdout=subprocess.DEVNULL)
    run("iconutil", "-c", "icns", folder, "-o", OUT / "icon.icns")


def main():
    facts_ = {} if TEST else facts.load()
    for d in (OUT, DIST / "app"):
        shutil.rmtree(d, ignore_errors=True)
    OUT.mkdir()
    shutil.copytree(ROOT / "static", OUT / "static")
    (OUT / "static/licences.txt").write_text(licences(), encoding="utf-8")
    (OUT / "release.json").write_text(json.dumps(facts_), encoding="utf-8")
    icon()
    env = {**os.environ, "JOB_AGENT_OUT": str(OUT), "JOB_AGENT_VERSION": config.VERSION}
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--distpath", DIST / "app", "--workpath", OUT / "work", ROOT / "packaging/app.spec", env=env, cwd=ROOT)
    shutil.rmtree(DIST / "app/Job Agent", ignore_errors=True) if MAC else None
    run(sys.executable, ROOT / "packaging/check.py")
    kind = platform.machine().lower().replace("amd64", "x64").replace("x86_64", "intel")
    name = f"Job-Agent-{config.VERSION}-{'mac-' + kind if MAC else 'windows-' + kind}{'-test' if TEST else ''}"
    if not MAC:
        print("Built", shutil.make_archive(str(DIST / name), "zip", DIST / "app", "Job Agent"))
        return
    stage, dmg = OUT / "dmg", DIST / f"{name}.dmg"
    stage.mkdir()
    run("ditto", DIST / "app/Job Agent.app", stage / "Job Agent.app")
    (stage / "Applications").symlink_to("/Applications")
    dmg.unlink(missing_ok=True)
    run("hdiutil", "create", "-quiet", "-volname", "Job Agent", "-srcfolder", stage, "-format", "UDZO", dmg)
    if os.environ.get("SIGN_AS"):
        run("codesign", "--sign", os.environ["SIGN_AS"], "--timestamp", dmg)
    if os.environ.get("NOTARY"):
        run("xcrun", "notarytool", "submit", dmg, "--keychain-profile", os.environ["NOTARY"], "--wait")
        run("xcrun", "stapler", "staple", dmg)
    print(f"Built {dmg} ({dmg.stat().st_size / 1e6:.0f} MB)" + ("" if os.environ.get("NOTARY") else ". Not notarised: other Macs will block it."))


if __name__ == "__main__":
    main()
