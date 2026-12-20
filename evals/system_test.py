"""Live system test: a real server process, real HTTP requests, real series (local only, never in CI).

    python evals/system_test.py --data <1st_cohort_SAX dir>

Reads the LLM key from the git-ignored .env, as scripts/run-local.ps1 does; without one, ST-10 is expected to differ.
With --record it writes evals/results/verification_system.json, with pseudonymous case codes only. Without it the
recorded result, which the test report cites, stays as it is. The exit code is 1 when a check fails.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from run_eval import EXCLUDE

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True, type=Path)
ap.add_argument("--record", action="store_true", help="replace the recorded result")
args = ap.parse_args()
DATA = args.data
WORK = Path(tempfile.mkdtemp(prefix="systemtest-"))  # server log and feedback file
env_file = ROOT / ".env"
for line in env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []:
    name, sep, value = line.partition("=")
    if sep and not name.strip().startswith("#"):
        os.environ.setdefault(name.strip(), value.split(" #")[0].strip().strip("'\""))

CODE, PORT = "verify-code", 8011
BASE = f"http://127.0.0.1:{PORT}"
env = dict(os.environ, DEMO_ACCESS_CODE=CODE, PYTHONUTF8="1", FEEDBACK_DIR=str(WORK / "fb"))
env.pop("NEURAL_VOTER", None); env.pop("FEEDBACK_REPO", None)
folders = sorted(p for p in DATA.iterdir() if p.is_dir() and p.name not in EXCLUDE)
H = {"x-access-code": CODE}
checks = []


def check(cid, what, ok, seen):
    checks.append(dict(id=cid, what=what, ok=bool(ok), seen=str(seen))); print(cid, "PASS" if ok else "FAIL", what, "|", seen, flush=True)


def files(k):
    return [("files", (p.name, p.read_bytes(), "application/dicom")) for p in sorted(folders[k - 1].iterdir()) if p.is_file()]


def wait(c, jid):
    stages = []
    while True:
        s = c.get(f"/api/analyses/{jid}", headers=H).json()
        if not stages or stages[-1] != s["stage"]:
            stages.append(s["stage"])
        if s["stage"] in ("done", "failed"):
            return s, stages
        time.sleep(0.2)


t0 = time.perf_counter()
log = open(WORK / "server.log", "w")
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "cinescout_api.app:app", "--app-dir", "api", "--port", str(PORT)],
                       cwd=ROOT, env=env, stdout=log, stderr=log)
out = {}
try:
    with httpx.Client(base_url=BASE, timeout=60) as c:
        while True:
            try:
                h = c.get("/api/health").json(); break
            except httpx.TransportError:
                time.sleep(0.3)
        out["startup_s"] = round(time.perf_counter() - t0, 1)
        check("ST-01", "Health endpoint reports the model as loaded", h["ok"] and h["model_loaded"], h["selector"])
        check("ST-02", "Web application is served at /", "<div id=\"root\">" in c.get("/").text, "index.html")
        r = c.post("/api/analyses", files=files(1)); check("ST-03", "Upload without an access code is refused", r.status_code == 401, r.status_code)
        r = c.get("/api/session", headers={"x-access-code": "wrong"}); check("ST-04", "Wrong access code is refused", r.status_code == 401, r.status_code)
        r = c.get("/api/unknown", headers=H); check("ST-05", "Unknown API path returns a JSON error", r.status_code == 404 and "detail" in r.json(), r.status_code)
        r = c.get("/..%2f..%2f.env"); leak = "LLM_API_KEY" in r.text
        check("ST-06", "Path traversal does not expose server files", not leak, f"{r.status_code}, web page returned")
        r = c.post("/api/analyses", headers=H, files=[("files", ("notes.txt", b"hello"))]); s, _ = wait(c, r.json()["id"])
        check("ST-07", "Non-DICOM upload is stopped with a reason and a fix", s["stage"] == "failed" and s["issues"][0]["fix"], s["issues"][0]["code"])
        r = c.post("/api/analyses", headers=H, files=files(1) + files(3)); s, _ = wait(c, r.json()["id"])
        check("ST-08", "Two series in one upload are stopped", s["stage"] == "failed", s["issues"][0]["code"])

        lat = []
        for k in range(1, 11):
            t = time.perf_counter(); jid = c.post("/api/analyses", headers=H, files=files(k)).json()["id"]
            s, stages = wait(c, jid); dt = time.perf_counter() - t
            res = s["result"]; d = res["decision"]
            lat.append(dict(case=f"P{k:02d}", seconds=round(dt, 2), pick=res["selection"]["image_no"], route=d["route"], status=d["status"],
                            verified=res["report"]["verifier_passed"], stages=stages, timings=res["timings_s"]))
            print(lat[-1]["case"], lat[-1]["seconds"], lat[-1]["pick"], d["route"], flush=True)
        out["latency"] = lat
        v = [x["seconds"] for x in lat]
        check("ST-09", "Ten real series finish, each within 30 s", max(v) <= 30, f"median {statistics.median(v):.1f} s, max {max(v):.1f} s")
        ref = {x["case"]: x["pred"] for x in json.loads((ROOT / "evals/results/selector_v0_2_arbitrated.json").read_text(encoding="utf-8"))["cases"]}
        same = sum(x["pick"] == ref[x["case"]] for x in lat)
        check("ST-10", "Live picks equal the recorded evaluation", same == len(lat), f"{same}/{len(lat)}")
        check("ST-11", "Every displayed report passed the verifier", all(x["verified"] for x in lat), f"{sum(x['verified'] for x in lat)}/{len(lat)}")
        r = c.post("/api/feedback", headers=H, json={"analysis_id": jid, "agree": True})
        rec = (Path(env["FEEDBACK_DIR"]) / "feedback.jsonl").read_text().splitlines()[-1]
        check("ST-12", "Feedback is stored without the analysis id", r.status_code == 204 and jid not in rec, r.status_code)

        one = files(1); codes = [c.post("/api/analyses", headers=H, files=one) for _ in range(7)]
        sc = [x.status_code for x in codes]
        check("ST-13", "Uploads beyond the waiting limit are refused", 503 in sc and sc.count(202) >= 3, sc)
        done = [wait(c, x.json()["id"])[0]["stage"] for x in codes if x.status_code == 202]
        check("ST-14", "All accepted uploads still finish", set(done) == {"done"}, done)
        left = [p for p in Path(tempfile.gettempdir()).glob("cinescout-*") if p.is_dir() and any(p.iterdir())]
        check("ST-15", "No uploaded file is left in the temporary directory", not left, f"{len(left)} folders")
finally:
    srv.terminate(); srv.wait()
out["checks"] = checks
if args.record:
    Path(__file__).with_name("results").joinpath("verification_system.json").write_text(json.dumps(out, indent=1) + "\n", newline="\n")
print("passed", sum(x["ok"] for x in checks), "of", len(checks))
sys.exit(0 if all(x["ok"] for x in checks) else 1)
