"""Daily sending. Two kinds of email leave from here: ones you scheduled yourself, with the text you had on screen, and,
only if you switched on automatic sending, ones the app picked (see picks.py). Picks wait in To review first, so you can
take any of them out before the day's sending starts. Other drafts are never picked up."""
import logging
from datetime import date, datetime, time, timedelta, timezone
from fastapi import HTTPException
from . import config, db, gmail

DEFAULT = {"on": False, "time": "10:00", "weekdays": True, "auto": False, "auto_from": "", "since": ""}      # auto_from: no picks go out before this day
LATE = timedelta(hours=6)      # a computer that was asleep catches up until then; after that, wait for the next day
EVERY = 75                     # seconds between checks, and so between emails
GAP = timedelta(minutes=4)     # between emails the app picked, so a full day's worth doesn't leave in one burst
NOTICE = timedelta(hours=1)    # the least time a pick is on show in To review before it can go out
_last_pick = None


def settings() -> dict:
    s = {**DEFAULT, **(db.get("schedule") or {})}
    return {**s, "auto": bool(s["auto"] and s["on"] and config.AUTO_SEND)}


def save(on: bool, at: str, weekdays: bool, auto: bool = False, auto_from: str | None = None) -> dict:
    new, old = {"on": on, "time": at, "weekdays": weekdays}, settings()
    same = all(old[k] == v for k, v in new.items())
    auto = auto and on and config.AUTO_SEND
    start = (old["auto_from"] if auto_from is None else auto_from) if auto else ""      # switching it off and on again starts at once
    db.put("schedule", {**new, "auto": auto, "auto_from": start, "since": old["since"] if same else db.now()})
    if not auto:                                   # switching it off stops the ones already waiting, too
        with db.connect() as con:
            con.execute("UPDATE drafts SET approved_at=NULL, auto=0, error='Automatic sending was turned off, so this one is waiting for you.' "
                        "WHERE status='draft' AND auto>0 AND approved_at IS NOT NULL")
    resume()
    return settings()


def _slot(day: date, s) -> datetime | None:
    if s["weekdays"] and day.weekday() > 4:
        return None
    return datetime.combine(day, time.fromisoformat(s["time"])).astimezone()


def next_slot(now=None) -> datetime | None:
    """When an email scheduled right now would start going out."""
    s, now = settings(), now or datetime.now().astimezone()
    if not s["on"]:
        return None
    return next(t for n in range(8) if (t := _slot(now.date() + timedelta(days=n), s)) and t > now)


def pause(text: str, now: datetime):
    db.put("schedule_hold", {"day": now.date().isoformat(), "text": text})


def resume():
    db.put("schedule_hold", None)


def status() -> dict:
    s, hold, t = settings(), db.get("schedule_hold"), next_slot()
    return {"on": s["on"], "time": s["time"], "weekdays": s["weekdays"], "auto": s["auto"], "can_auto": config.AUTO_SEND,
            "auto_from": s["auto_from"] if s["auto"] and s["auto_from"] > date.today().isoformat() else "", "next": t.astimezone(timezone.utc).isoformat() if t else None,
            "paused": hold["text"] if s["on"] and hold else ""}


def _give_back(draft_id: int, why: str):
    with db.connect() as con:
        con.execute("UPDATE drafts SET approved_at=NULL, error=? WHERE id=? AND status='draft'", (why, draft_id))


def _problem(con, d) -> str:
    if con.execute("SELECT status FROM jobs WHERE id=?", (d["job_id"],)).fetchone()[0] == "skipped":
        return "Not sent, because you skipped this job."
    if d["kind"] == "followup" and con.execute("SELECT 1 FROM drafts WHERE lower(to_email)=lower(?) AND kind='first' AND replied=1", (d["to_email"],)).fetchone():
        return "Not sent, because they already replied."
    return ""


async def tick(deliver, now: datetime | None = None) -> str:
    """Sends at most one email. Returns what happened, for the log and the tests."""
    global _last_pick
    s, now = settings(), now or datetime.now().astimezone()
    slot = _slot(now.date(), s) if s["on"] else None
    if not slot or not slot <= now <= slot + LATE or datetime.fromisoformat(s["since"]) > slot:
        return "closed"                            # turned on or changed after today's time: start tomorrow
    hold = db.get("schedule_hold")
    if hold and hold["day"] == now.date().isoformat():
        return "paused"
    picks = s["auto"] and now.date().isoformat() >= s["auto_from"]
    with db.connect() as con:
        waiting = [dict(r) for r in con.execute("SELECT * FROM drafts WHERE status='draft' AND approved_at IS NOT NULL ORDER BY auto>0, auto DESC, approved_at, id")]
        waiting = [(d, _problem(con, d)) for d in waiting if datetime.fromisoformat(d["approved_at"]) <= slot - (NOTICE if d["auto"] else timedelta()) and (picks or not d["auto"])]
    for d, problem in waiting:
        if problem:
            _give_back(d["id"], problem)
            continue
        if not gmail.connected():
            pause("Google signed you out. Connect Gmail in Setup and sending will carry on.", now)
            return "paused"
        if d["auto"] and _last_pick and timedelta() <= now - _last_pick < GAP:
            return "spacing"
        try:
            await deliver(d["id"], approved_at=d["approved_at"])
        except HTTPException as e:
            if e.status_code == 429:
                return "limit"                     # room opens up again as yesterday's emails pass 24 hours
            if e.status_code == 409:
                _give_back(d["id"], str(e.detail))
                continue
            pause(str(e.detail), now)
            return "paused"
        except gmail.Offline:
            return "offline"                       # nothing was sent; try again shortly
        except gmail.NotConnected as e:
            pause(str(e), now)
            return "paused"
        except gmail.Rejected as e:
            _give_back(d["id"], str(e))
            pause("Gmail refused an email, so sending stopped for today. Check it in To review.", now)
            return "paused"
        except Exception as e:                     # it may have gone out, so never send it again by itself
            logging.exception("scheduled send")
            pause("An email may or may not have been sent, so sending stopped for today. Check your Gmail Sent folder.", now)
            return "paused"
        if hold:
            resume()
        if d["auto"]:
            _last_pick = now
        return "sent"
    return "empty"
