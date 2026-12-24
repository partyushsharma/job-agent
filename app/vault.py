"""Encrypts the Gmail sign-in on disk. The key sits in the computer's own password store: Keychain on a
Mac, Credential Manager on Windows. Copying the data folder to another computer therefore copies nothing usable."""
import base64
import json
import os
import sys
import nacl.exceptions
import nacl.secret
import nacl.utils
from . import config

NAME, USER = "Job Agent" + config.MARK, "data key"
_cached: bytes | None = None
_refused = False                    # you said no: don't ask again until there is something new to save


class Locked(Exception): ...        # the password store refused, or its key is gone


def _store():
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        raise Locked("no password store")
    return Keyring()


def _key(create: bool) -> bytes:
    global _cached, _refused
    if _cached:
        return _cached
    if _refused and not create:
        raise Locked("refused")
    try:
        store = _store()
        found = store.get_password(NAME, USER)
        if not found and create:
            found = base64.b64encode(nacl.utils.random(32)).decode()
            store.set_password(NAME, USER, found)
    except Locked:
        raise
    except Exception as e:
        _refused = True
        raise Locked(type(e).__name__)
    if not found:
        raise Locked("no key")
    _cached, _refused = base64.b64decode(found), False
    return _cached


def write(path, obj: dict):
    if config.SEAL:
        box = nacl.secret.SecretBox(_key(create=True)).encrypt(json.dumps(obj).encode())
        obj = {"sealed": base64.b64encode(box).decode()}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f)


def read(path) -> dict | None:
    """None when there is nothing there, or it can't be opened on this computer."""
    try:
        obj = json.loads(path.read_text())
        if "sealed" in obj:
            obj = json.loads(nacl.secret.SecretBox(_key(create=False)).decrypt(base64.b64decode(obj["sealed"])))
        return obj if isinstance(obj, dict) else None
    except (OSError, ValueError, TypeError, Locked, nacl.exceptions.CryptoError):
        return None


def warm():
    """Opens the password store once, at start, if a sign-in is saved."""
    if config.SEAL and config.TOKEN_PATH.exists():
        read(config.TOKEN_PATH)


def forget():
    global _cached
    _cached = None
    if config.SEAL:
        try:
            _store().delete_password(NAME, USER)
        except Exception:
            pass                                   # there was no key, or no store
