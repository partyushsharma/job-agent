"""Gmail with the send-only permission: this app cannot read your mailbox."""
import base64
import hashlib
import json
import re
import secrets
import time
from email.message import EmailMessage
from email.utils import make_msgid
from urllib.parse import urlencode
import httpx
from . import config, vault

SCOPE = "https://www.googleapis.com/auth/gmail.send"
_pending: dict[str, tuple[str, float]] = {}


class NotConnected(Exception): ...
class Rejected(Exception): ...      # Google said no: nothing was sent
class Offline(Rejected): ...        # never reached Google: fine to try again
class Unknown(Exception): ...       # connection dropped: it may have been sent


def _client() -> tuple[str, str]:
    c = vault.read(config.CLIENT_PATH) or {}
    if c.get("client_id") and c.get("client_secret"):
        return c["client_id"], c["client_secret"]
    return config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET


def own_key() -> bool:
    """Whether you chose a key file here, instead of using the one built into the downloadable app."""
    return config.CLIENT_PATH.exists()


def configured():
    return all(_client())


def save_client(data: bytes):
    """Takes the file Google offers when you create a Desktop client. Only the ID and secret are kept."""
    try:
        doc = json.loads(data)
        kinds = set(doc)
    except (ValueError, TypeError):
        raise ValueError("That isn't a Google key file. Choose the JSON file you downloaded from Google.")
    if "web" in kinds:
        raise ValueError("This key is for a web application. In Google, create a client of type Desktop app and download that file.")
    key = doc["installed"] if isinstance(doc, dict) and isinstance(doc.get("installed"), dict) else {}
    cid, secret = key.get("client_id"), key.get("client_secret")
    if not (isinstance(cid, str) and re.fullmatch(r"[\w-]+\.apps\.googleusercontent\.com", cid) and isinstance(secret, str) and re.fullmatch(r"[\w-]{10,200}", secret)):
        raise ValueError("That file has no Google client ID and secret. Choose the JSON file you downloaded for your Desktop app client.")
    if _client()[0] != cid:
        config.TOKEN_PATH.unlink(missing_ok=True)      # a sign-in only works with the client it was made for
    _save(config.CLIENT_PATH, {"client_id": cid, "client_secret": secret})


def _until(tok) -> float | None:
    """When Google ends this sign-in: 7 days after it, while the Google project is in testing."""
    if "until" in tok:
        return tok["until"]
    left = tok.get("refresh_token_expires_in")
    return tok["expires_at"] + 60 - tok["expires_in"] + left if left else None


def signed_in_until() -> float | None:
    try:
        return _until(vault.read(config.TOKEN_PATH) or {})
    except KeyError:
        return None


def connected():
    return configured() and vault.read(config.TOKEN_PATH) is not None and (signed_in_until() or time.time() + 1) > time.time()


def _save(path, obj):
    try:
        vault.write(path, obj)
    except vault.Locked:
        raise NotConnected("Your computer's password store didn't allow Job agent in, so the sign-in wasn't saved. Choose Allow when it asks, then connect Gmail again.")


async def disconnect() -> bool:
    """Ends the permission at Google too, not only here. False means Google could not be told."""
    tok = vault.read(config.TOKEN_PATH) or {}
    config.TOKEN_PATH.unlink(missing_ok=True)
    key = tok.get("refresh_token") or tok.get("access_token")
    if not key:
        return True
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post("https://oauth2.googleapis.com/revoke", data={"token": key})
        return r.status_code in (200, 400)         # 400: it had already ended
    except httpx.HTTPError:
        return False


def auth_url() -> str:
    if not configured():
        raise NotConnected("Choose your Google key file in Setup first.")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    for k in [k for k, (_, t) in _pending.items() if time.time() - t > 600]:
        del _pending[k]
    _pending[state] = (verifier, time.time())
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": _client()[0], "redirect_uri": config.REDIRECT_URI, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})


async def _token(data) -> dict:
    cid, secret = _client()
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://oauth2.googleapis.com/token", data={"client_id": cid, "client_secret": secret, **data})
    if r.status_code >= 500:
        raise httpx.HTTPError("Google is having a problem")
    if r.status_code != 200:
        raise NotConnected("Google sign-in expired or was refused. Connect Gmail again in Setup.")
    return r.json()


async def finish(state, code):
    verifier, started = _pending.pop(state, (None, 0))
    if not verifier or time.time() - started > 600:
        raise NotConnected("This sign-in link is no longer valid. Start again from Setup.")
    tok = await _token({"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": config.REDIRECT_URI})
    if SCOPE not in tok.get("scope", ""):
        raise NotConnected("The permission to send email was not granted.")
    tok["expires_at"] = time.time() + tok["expires_in"] - 60
    _save(config.TOKEN_PATH, tok)


async def _access() -> str:
    if not connected():
        raise NotConnected("Connect Gmail in Setup first.")
    tok = vault.read(config.TOKEN_PATH)
    if tok["expires_at"] < time.time():
        try:
            new = await _token({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
        except httpx.HTTPError:
            raise Offline("Could not reach Google. Nothing was sent.")
        tok["until"] = time.time() + new["refresh_token_expires_in"] if new.get("refresh_token_expires_in") else _until(tok)
        tok.update(new, expires_at=time.time() + new["expires_in"] - 60)
        _save(config.TOKEN_PATH, tok)
    return tok["access_token"]


def build(to, subject, body, attachment: tuple[str, bytes] | None, reply_to_id=None) -> tuple[bytes, str]:
    msg = EmailMessage()
    msg["To"], msg["Subject"] = to, " ".join(subject.split())
    msg["Message-ID"] = mid = make_msgid(domain="job-agent.local")
    if reply_to_id:
        msg["In-Reply-To"] = msg["References"] = reply_to_id
    msg.set_content(body)
    if attachment:
        name, data = attachment
        sub = {"pdf": "pdf", "docx": "vnd.openxmlformats-officedocument.wordprocessingml.document"}.get(name.lower().rsplit(".", 1)[-1])
        msg.add_attachment(data, maintype="application", subtype=sub or "octet-stream", filename=name)
    return msg.as_bytes(), mid


async def send(raw: bytes, thread_id=None) -> str:
    access = await _access()
    payload = {"raw": base64.urlsafe_b64encode(raw).decode()}
    if thread_id:
        payload["threadId"] = thread_id
    try:
        async with httpx.AsyncClient(timeout=45) as c:
            r = await c.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", json=payload,
                             headers={"Authorization": f"Bearer {access}"})
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise Offline("Could not reach Gmail. Nothing was sent.")
    except httpx.HTTPError:
        raise Unknown("The connection dropped while sending. Check your Gmail Sent folder before trying again.")
    if r.status_code == 401:
        raise NotConnected("Gmail needs you to sign in again. Reconnect it in Setup.")
    if r.status_code >= 500:
        raise Unknown("Gmail had a problem while sending. Check your Gmail Sent folder before trying again.")
    if r.status_code != 200:
        raise Rejected(f"Gmail refused this email (code {r.status_code}). Nothing was sent.")
    return r.json().get("threadId", "")
