"""The release details that only you can supply. Read by the packaging scripts, never by the running app."""
import json
import re
from . import config

PATH = config.ROOT / "packaging/release.json"
NEEDED = {"site": r"https://[a-z0-9.-]+\.[a-z]{2,}", "email": r"[^@\s]+@[^@\s]+\.[a-z]{2,}", "developer": r".{2,80}", "city": r".{2,80}"}
GOOGLE = {"google_client_id": r"[\w-]+\.apps\.googleusercontent\.com", "google_client_secret": r"[\w-]{10,200}"}


def load(google=True) -> dict:
    try:
        have = json.loads(PATH.read_text(encoding="utf-8"))
    except OSError:
        raise SystemExit("Copy packaging/release.example.json to packaging/release.json and fill it in first.")
    want = {**NEEDED, **(GOOGLE if google else {})}
    bad = [k for k, rx in want.items() if not re.fullmatch(rx, str(have.get(k) or "").rstrip("/"), re.I) or "your-domain" in str(have.get(k)) or str(have[k]).startswith("Your ")]
    if bad:
        raise SystemExit("Fill these in, in packaging/release.json: " + ", ".join(bad))
    return {k: str(have[k]).rstrip("/") for k in want}
