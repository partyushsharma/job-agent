import asyncio, json, sqlite3, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import pytest
from app import config, db, gmail, main, schedule
from test_app import TEXT, box, c, setup_job  # noqa: F401

MON = datetime(2026, 1, 5, 10, 0).astimezone()          # a Monday, at the sending time
EARLY = "2026-01-02T00:00:00+00:00"


def tick(now=MON):
    return asyncio.run(schedule.tick(main.deliver, now))


def drafts_for(c, n=1, approve=True):
    ds = [c.post("/api/drafts", json={"contact_id": i}).json()["id"] for i in setup_job(c, n)]
    assert c.put("/api/schedule", json={"on": True, "time": "10:00", "weekdays": True}).status_code == 200
    db.put("schedule", {**db.get("schedule"), "since": EARLY})
    if approve:
        for d in ds:
            assert c.post(f"/api/drafts/{d}/schedule", json=TEXT).status_code == 200
        at("approved_at", EARLY)
    return ds


def at(col, value, draft=None):
    with db.connect() as con:
        con.execute(f"UPDATE drafts SET {col}=? WHERE status!='discarded' AND id=coalesce(?,id)", (value, draft))


def row(d):
    with db.connect() as con:
        return dict(con.execute("SELECT * FROM drafts WHERE id=?", (d,)).fetchone())


def test_drafts_you_did_not_schedule_never_go_out(c, box):
    drafts_for(c, 3, approve=False)
    assert tick() == "empty" and box == []


def test_sends_the_exact_text_once_in_the_window(c, box):
    [d] = drafts_for(c)
    assert c.get("/api/state").json()["counts"] | {"drafts": 0, "scheduled": 1} == c.get("/api/state").json()["counts"]
    for shut in (MON - timedelta(minutes=1), MON + timedelta(hours=6, minutes=1), MON - timedelta(days=1), MON - timedelta(days=2)):
        assert tick(shut) == "closed"
    assert box == [] and tick(MON + timedelta(hours=5)) == "sent" and tick() == "empty"
    assert len(box) == 1 and box[0][0]["Subject"] == TEXT["subject"] and box[0][0].get_body().get_content().strip() == TEXT["body"]
    assert next(box[0][0].iter_attachments()).get_filename() == "cv.txt" and row(d)["status"] == "sent"
    assert c.get("/api/tracker").json()[0]["events"][0]["text"].startswith("Email sent to")


def test_one_email_per_check_and_weekends(c, box):
    drafts_for(c, 3)
    assert [tick() for _ in range(4)] == ["sent", "sent", "sent", "empty"] and len(box) == 3
    c.put("/api/schedule", json={"on": True, "time": "10:00", "weekdays": False})
    db.put("schedule", {**db.get("schedule"), "since": EARLY})
    assert tick(MON - timedelta(days=1)) == "empty"                       # Sunday is open now


def test_scheduled_or_switched_on_after_todays_time_waits(c, box):
    drafts_for(c)
    at("approved_at", (MON + timedelta(minutes=5)).isoformat())
    assert tick(MON + timedelta(hours=1)) == "empty" and tick(MON + timedelta(days=1)) == "sent"
    late = (MON + timedelta(minutes=5)).isoformat()
    db.put("schedule", {**db.get("schedule"), "since": late})
    assert tick(MON + timedelta(hours=1)) == "closed"
    c.put("/api/schedule", json={"on": True, "time": "10:00", "weekdays": True})
    assert db.get("schedule")["since"] == late                            # saving without a change keeps today's run
    c.put("/api/schedule", json={"on": True, "time": "09:00", "weekdays": True})
    assert db.get("schedule")["since"] != late


def test_off_means_off(c, box):
    [d] = drafts_for(c)
    c.put("/api/schedule", json={"on": False, "time": "10:00", "weekdays": True})
    assert tick() == "closed" and c.get("/api/state").json()["schedule"]["next"] is None
    assert c.post(f"/api/drafts/{d}/schedule", json=TEXT).status_code == 409
    for bad in ("25:00", "10:0", "x", "10:00:00"):
        assert c.put("/api/schedule", json={"on": True, "time": bad}).status_code == 422


def test_editing_or_taking_back_cancels(c, box):
    a, b = drafts_for(c, 2)
    c.put(f"/api/drafts/{a}", json={**TEXT, "subject": "Changed my mind"})
    c.delete(f"/api/drafts/{b}/schedule")
    assert tick() == "empty" and box == []
    c.post(f"/api/drafts/{a}/schedule", json=TEXT)
    with pytest.raises(main.HTTPException) as e:                          # edited between the check and the send
        asyncio.run(main.deliver(a, approved_at=EARLY))
    assert e.value.status_code == 409 and box == []


def test_never_twice_when_you_press_send_too(c, box):
    [d] = drafts_for(c)
    with ThreadPoolExecutor(4) as ex:
        jobs = [ex.submit(tick), ex.submit(c.post, f"/api/drafts/{d}/send", json=TEXT), ex.submit(tick)]
        [j.result() for j in jobs]
    assert len(box) == 1 and row(d)["status"] == "sent"


def test_limit_is_shared_and_frees_up(c, box):
    ds = drafts_for(c, 3)
    p = c.get("/api/state").json()["prefs"]
    c.put("/api/prefs", json={**p, "daily_limit": 1})
    assert [tick(), tick()] == ["sent", "limit"] and len(box) == 1
    at("sent_at", EARLY, ds[0])
    assert tick() == "sent" and len(box) == 2 and row(ds[2])["approved_at"]


@pytest.mark.parametrize("err,does,status,kept,again", [
    (gmail.Offline("offline"), "offline", "draft", True, "sent"), (gmail.NotConnected("sign in"), "paused", "draft", True, "paused"),
    (gmail.Rejected("no"), "paused", "draft", False, "paused"), (gmail.Unknown("maybe"), "paused", "unknown", True, "paused"), (RuntimeError("x"), "paused", "unknown", True, "paused")])
def test_failures(c, box, monkeypatch, err, does, status, kept, again):
    [d] = drafts_for(c)
    ok = gmail.send
    async def fail(*a): raise err
    monkeypatch.setattr(gmail, "send", fail)
    assert tick() == does and row(d)["status"] == status and bool(row(d)["approved_at"]) == kept
    monkeypatch.setattr(gmail, "send", ok)
    assert tick() == again
    assert bool(c.get("/api/state").json()["schedule"]["paused"]) == (again == "paused")
    after = tick(MON + timedelta(days=1))
    assert len(box) == (1 if kept and status == "draft" else 0), after    # a doubtful one is never sent again by itself


def test_signed_out_pauses_until_you_connect(c, box, monkeypatch):
    drafts_for(c)
    monkeypatch.setattr(gmail, "connected", lambda: False)
    assert tick() == "paused" and "Connect Gmail" in c.get("/api/state").json()["schedule"]["paused"]
    monkeypatch.setattr(gmail, "connected", lambda: True)
    async def fine(state, code): pass
    monkeypatch.setattr(gmail, "finish", fine)
    c.get("/oauth/callback", params={"state": "s", "code": "x"})
    assert c.get("/api/state").json()["schedule"]["paused"] == "" and tick() == "sent"


def test_skips_what_no_longer_makes_sense(c, box):
    a, b, d = drafts_for(c, 3)
    c.post(f"/api/jobs/{row(a)['job_id']}/status", json={"status": "skipped"})
    c.post(f"/api/drafts/{b}/stop")
    assert tick() == "sent" and [m["To"] for m, _ in box] == [row(d)["to_email"]]
    assert "skipped" in row(a)["error"] and not row(a)["approved_at"] and row(b)["status"] == "discarded"
    at("sent_at", EARLY, d)
    f = c.post(f"/api/drafts/{d}/followup").json()["id"]
    c.post(f"/api/drafts/{f}/schedule", json=TEXT); at("approved_at", EARLY, f)
    c.post(f"/api/drafts/{d}/replied")
    assert tick() == "empty" and "already replied" in row(f)["error"] and len(box) == 1


def test_google_sign_in_end_is_known(c, monkeypatch):
    now = time.time()
    def token(**kw):
        config.TOKEN_PATH.write_text(json.dumps({"access_token": "a", "refresh_token": "r", "expires_in": 3600, "expires_at": now + 3540, **kw}))
    token(refresh_token_expires_in=604800)
    assert abs(gmail.signed_in_until() - now - 604800) < 5 and gmail.connected()
    token(until=now - 1)
    assert not gmail.connected()
    token()
    assert gmail.signed_in_until() is None and gmail.connected()
    token(expires_at=now - 10, refresh_token_expires_in=604800)
    async def fresh(self, u, data=None, **_): return gmail.httpx.Response(200, json={"access_token": "b", "expires_in": 3600})
    before = gmail.signed_in_until()
    monkeypatch.setattr(gmail.httpx.AsyncClient, "post", fresh)
    assert asyncio.run(gmail._access()) == "b" and gmail.signed_in_until() == before      # a refresh doesn't push the date out
    token(expires_at=now - 10)
    async def down(self, u, data=None, **_): return gmail.httpx.Response(503)
    monkeypatch.setattr(gmail.httpx.AsyncClient, "post", down)
    with pytest.raises(gmail.Offline):
        asyncio.run(gmail._access())


def test_older_database_gets_the_new_column(c):
    with sqlite3.connect(config.DB_PATH) as con:
        con.execute("ALTER TABLE drafts DROP COLUMN approved_at")
    db.init(); db.init()
    with db.connect() as con:
        assert "approved_at" in {r["name"] for r in con.execute("PRAGMA table_info(drafts)")}
