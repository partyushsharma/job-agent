"""Runs the finished app, not the source, and uses it like a new person would. Everything it makes is removed again."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAC = sys.platform == "darwin"
APP = ROOT / "dist/app" / ("Job Agent.app/Contents/MacOS/Job Agent" if MAC else "Job Agent/Job Agent.exe")
sys.path.insert(0, str(ROOT / "tests"))
RESUME = (ROOT / "tests/conftest.py").read_text(encoding="utf-8").split('RESUME = """')[1].split('"""')[0]
MARK = " build check"                              # its own password-store entry and login item, never the real ones


def pdf(text: str) -> bytes:
    """A small real PDF, so the packaged PDF reader is used."""
    rows = "".join(f"({''.join(c if 31 < ord(c) < 127 else '-' for c in ln).replace(chr(92), '').replace('(', '').replace(')', '')}) Tj T*\n" for ln in text.splitlines())
    body = f"BT /F1 9 Tf 40 800 Td 12 TL\n{rows}ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(body), body), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out)); out += b"%d 0 obj" % i + o + b"endobj\n"
    x = len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    P, data = port(), Path(tempfile.mkdtemp(prefix="job-agent-check-"))
    env = {**os.environ, "PORT": str(P), "PHONE_HOST": "127.0.0.1", "DATA_DIR": str(data), "JOB_AGENT_MARK": MARK, "LLM_BASE_URL": "http://127.0.0.1:9/v1"}
    for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "PYTHONPATH"):
        env.pop(k, None)

    def call(path, method="GET", body=None, raw=None, kind="application/json", ok=200):
        req = urllib.request.Request(f"http://127.0.0.1:{P}{path}", raw or (json.dumps(body).encode() if body is not None else None), {"X-Job-Agent": "1", "Content-Type": kind}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                code, text = r.status, r.read()
        except urllib.error.HTTPError as e:
            code, text = e.code, e.read()
        assert code == ok, (path, code, text[:300])
        return json.loads(text) if text[:1] in b"{[" else text.decode()

    def upload(path, name, content, ok=200):
        b = "----check"
        return call(path, "POST", raw=f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n'.encode() + content + f"\r\n--{b}--\r\n".encode(), kind=f"multipart/form-data; boundary={b}", ok=ok)

    def start():
        p, t = subprocess.Popen([str(APP), "--quiet"], env=env, cwd=tempfile.gettempdir()), time.time()
        while True:
            try:
                assert call("/api/hello")["app"] == "job-agent"
                return p, time.time() - t
            except (OSError, urllib.error.URLError):
                assert p.poll() is None and time.time() - t < 60, "the app did not start"
                time.sleep(0.1)

    said = lambda m: print("  ok:", m)
    p, took = start()
    try:
        said(f"starts in {took:.1f} s")
        again = subprocess.run([str(APP), "--quiet"], env=env, timeout=60)
        assert again.returncode == 0 and p.poll() is None
        said("a second copy steps aside")
        assert "<title>Job agent" in call("/") and "PyInstaller" in call("/static/licences.txt") and call("/api/state")["app"]["packaged"]
        said("screens and licences are inside")
        rel, st = json.loads((ROOT / "build/release.json").read_text(encoding="utf-8")), call("/api/state")
        assert st["gmail"] == {"configured": bool(rel.get("google_client_id")), "connected": False, "until": None, "own_key": False} and st["app"]["site"] == rel.get("site", "") and st["app"]["email"] == rel.get("email", "")
        assert not rel or rel["google_client_id"] in call("/api/gmail/connect", "POST")["url"]
        said("release details are inside" if rel else "no release details, as asked with --test")
        # A saved search date keeps this check from asking the job sites for anything.
        import sqlite3
        with sqlite3.connect(data / "app.db", timeout=10) as con:
            con.execute("INSERT INTO kv VALUES('last_refresh',?)", (json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()), "added": 0, "failed": []}),))
        con.close()
        prof = upload("/api/resume", "Asha.pdf", pdf(RESUME))
        assert "verma" in prof["name"].lower() and "Python" in prof["skills"], prof
        said("reads a PDF resume")
        assert call("/api/state")["schedule"]["can_auto"] is False and call("/api/state")["max_daily"] == 20
        said("never sends without asking, and stops at 20 a day")
        job = call("/api/jobs", "POST", {"title": "Backend Engineer", "company": "Acme", "location": "Pune", "url": "https://example.org/1", "description": "Python and PostgreSQL. Write to jobs@acme-sample.io"})
        draft = call("/api/drafts", "POST", {"contact_id": job["contacts"][0]["id"]})
        assert "Acme" in call("/api/drafts")[0]["body"] and draft["id"]
        said("scores a job and writes an email")
        assert len(call("/api/phone/pair", "POST")["matrix"]) > 20
        said("shows a phone pairing code")
        key = {"installed": {"client_id": "1-check.apps.googleusercontent.com", "client_secret": "CHECK-not-a-real-key"}}
        upload("/api/gmail/client", "k.json", json.dumps(key).encode())
        saved = (data / "google_client.json").read_text()
        assert "sealed" in saved and "CHECK" not in saved
        p.terminate(); p.wait(20)
        p, _ = start()
        assert call("/api/state")["gmail"]["configured"] and call("/api/gmail/connect", "POST")["url"].startswith("https://accounts.google.com/")
        said("seals the Google key, and opens it again after a restart")
        call("/api/erase", "POST", {"confirm": "ERASE"})
        left = b"".join(f.read_bytes() for f in data.glob("*") if f.is_file()).lower()
        assert not (data / "resume.bin").exists() and not (data / "google_client.json").exists() and b"verma" not in left
        said("deletes everything")
        assert "code=" not in (data / "app.log").read_text(encoding="utf-8")
    finally:
        p.terminate()
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()
        if MAC:                                    # normally gone already, with "deletes everything"
            subprocess.run(["security", "delete-generic-password", "-s", "Job Agent" + MARK], capture_output=True)
        import shutil
        shutil.rmtree(data, ignore_errors=True)
    print("The packaged app works.")


if __name__ == "__main__":
    main()
