"""Settings come from .env; nothing secret is kept in code."""
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

VERSION = "1.0.0"
MARK = os.getenv("JOB_AGENT_MARK") or ""           # keeps a build check away from a real install
PACKAGED = bool(getattr(sys, "frozen", False))     # the downloadable app, rather than this folder
ROOT = Path(sys._MEIPASS) if PACKAGED else Path(__file__).resolve().parent.parent


def _own_folder() -> Path:
    """Where an installed app may keep things: private to the person signed in to the computer."""
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Job Agent"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Job Agent"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "job-agent"


def _release() -> dict:
    """Facts baked into the downloadable app by packaging/build.py: Google client, website, contact."""
    try:
        return json.loads((ROOT / "release.json").read_text(encoding="utf-8")) if PACKAGED else {}
    except (OSError, ValueError):
        return {}


load_dotenv((_own_folder() if PACKAGED else ROOT) / ".env")
RELEASE = _release()
SITE = (os.getenv("SITE") or RELEASE.get("site") or "").rstrip("/")
SUPPORT = os.getenv("SUPPORT_EMAIL") or RELEASE.get("email") or ""

DATA = Path(os.getenv("DATA_DIR") or (_own_folder() if PACKAGED else ROOT / "data"))
DB_PATH = DATA / "app.db"
PORT = int(os.getenv("PORT") or 8765)
SEAL = PACKAGED or os.getenv("SEAL") == "1"        # encrypt the Gmail sign-in, with the key in the system's password store

# Any OpenAI-compatible server: Ollama, vLLM, OpenRouter...
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "http://localhost:11434/v1").rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL") or "granite4:micro"     # Apache 2.0, so anyone may use it for anything
LLM_SIZE = {"granite4:micro": "2.1 GB", "qwen2.5:1.5b": "1 GB"}.get(LLM_MODEL, "")
LLM_API_KEY = os.getenv("LLM_API_KEY") or ""
LLM_LOCAL = any(h in LLM_BASE_URL for h in ("//localhost", "//127.0.0.1"))
OLLAMA = LLM_BASE_URL.removesuffix("/v1") if LLM_LOCAL and LLM_BASE_URL.endswith(":11434/v1") else ""

# The downloadable app shares one Google client. Google treats a desktop app's secret as public:
# developers.google.com/identity/protocols/oauth2. Signing in still needs the person and their approval.
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID") or RELEASE.get("google_client_id") or ""
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET") or RELEASE.get("google_client_secret") or ""
TOKEN_PATH = DATA / "gmail_token.json"
CLIENT_PATH = DATA / "google_client.json"   # chosen in Setup; used before the two values above
REDIRECT_URI = f"http://127.0.0.1:{PORT}/oauth/callback"

FOLLOWUP_DAYS = 5
STRONG = 70               # score that earns a draft and a phone notification
# The downloadable app always asks before each email and stops at 20 a day: that is what its privacy policy and Google's
# review say. Your own copy can go further, with MAX_DAILY_LIMIT and AUTO_SEND=1 in .env.
MAX_DAILY_LIMIT = 20 if PACKAGED else min(int(os.getenv("MAX_DAILY_LIMIT") or 20), 100)
AUTO_SEND = not PACKAGED and os.getenv("AUTO_SEND") == "1"

DEFAULT_BOARDS = {
    "greenhouse": ["druva", "groww", "razorpaysoftwareprivatelimited", "inmobi", "rubrik",
                   "mongodb", "okta", "databricks", "stripe", "gitlab"],
    "lever": ["cred", "fampay", "hevodata", "jumpcloud", "zeta", "mindtickle", "paytm", "meesho"],
    "ashby": ["atlan", "sarvam"],
}
DEFAULT_PREFS = {
    "target_roles": [], "locations": ["India"], "country": "India", "remote_ok": True,
    "daily_limit": 10, "auto_draft": True, "boards": DEFAULT_BOARDS,
}
