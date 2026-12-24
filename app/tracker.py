"""One record per job you acted on: where it stands, what happened, and when to look again."""
import re
from datetime import date, timedelta
from . import db

STAGES = ["applied", "replied", "interview", "offer", "rejected"]
WAIT_DAYS = 7


def log(con, job_id, text):
    con.execute("INSERT INTO events(job_id,at,text) VALUES(?,?,?)", (job_id, db.now(), text))


def record(con, job_id, text, channel=""):
    """Note an action, and start tracking the job if this is the first one."""
    con.execute("INSERT OR IGNORE INTO applications(job_id,stage,channel,applied_at,follow_up_on) VALUES(?,'applied',?,?,?)",
                (job_id, channel, db.now(), (date.today() + timedelta(days=WAIT_DAYS)).isoformat()))
    con.execute("UPDATE jobs SET status='applied' WHERE id=?", (job_id,))
    log(con, job_id, text)


def move(con, job_id, stage):
    cur = con.execute("SELECT stage FROM applications WHERE job_id=?", (job_id,)).fetchone()
    if cur and cur[0] != stage:
        # Once they answer, a "no reply yet" reminder makes no sense.
        con.execute("UPDATE applications SET stage=?, follow_up_on=CASE WHEN ?='applied' THEN follow_up_on ELSE NULL END WHERE job_id=?", (stage, stage, job_id))
        log(con, job_id, f"Moved to {stage}")


def due(con) -> int:
    return con.execute("SELECT count(*) FROM applications WHERE follow_up_on<=? AND stage NOT IN ('rejected')", (date.today().isoformat(),)).fetchone()[0]


def person_key(url: str) -> str:
    m = re.match(r"https?://(?:[\w-]+\.)?linkedin\.com/in/([^/?#\s]+)", url.strip(), re.I)
    return f"https://www.linkedin.com/in/{m[1].lower()}/" if m else ""
