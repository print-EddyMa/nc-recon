"""Many crews, one internet address, and a server that dies on them.

    python scripts/count_stress.py [crews] [kills]

Starts a real server on scratch data, sends every crew's results at once from
one address (a county office, or phones behind one carrier), kills the server
without warning while they are sending, and starts it again. Phones resend
what was not confirmed, as the app does. Then every result is checked: none
lost, none twice, none changed."""
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("STRESS_PORT", "8241"))
BASE = f"http://127.0.0.1:{PORT}"
LEVELS = ["no_damage", "affected", "minor", "major", "destroyed", "unreached"]


def call(path, body=None, timeout=20):
    req = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def start(d):
    env = {**os.environ, "PORT": str(PORT), "NCR_OPEN_ACCESS": "1", "TERRATRIAGE_TOKEN": "stress", "NCR_COUNT_DIR": f"{d}/count", "NCR_FIELD_DIR": f"{d}/field",
           "NCR_OPS_OUT": f"{d}/ops", "NCR_AUDIT_LOG": f"{d}/audit.log", "NCR_JOBS_FILE": f"{d}/jobs.json", "NCR_KEYS_FILE": f"{d}/keys.json",
           "NCR_OPS_REGISTRY": f"{d}/registry.yaml", "NCR_OPS_CACHE": f"{d}/cache", "NCR_TRUTH_DIR": f"{d}/truth", "NCR_LABELS_DIR": f"{d}/labels",
           "NCR_BASELINE_DIR": f"{d}/baseline", "NCR_RECOVERY_DIR": f"{d}/recovery"}
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=open(f"{d}/server.log", "ab"))
    t = time.time()
    while time.time() - t < 40:
        try:
            call("/ops/count", timeout=2)
            return p, time.time() - t
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    raise SystemExit(open(f"{d}/server.log").read()[-2000:])


def main():
    crews, kills = (int(a) for a in (sys.argv[1:] + ["10", "2"][len(sys.argv) - 1:])[:2])
    rng = random.Random(4)
    with tempfile.TemporaryDirectory() as d:
        for sub in ("count", "field", "ops", "cache", "truth", "labels", "baseline", "recovery"):
            os.makedirs(f"{d}/{sub}")
        srv, up = start(d)
        rows = "\n".join(f"{35.5 + rng.random() * .08:.6f},{-82.4 + rng.random() * .08:.6f},{i} Main St" for i in range(4000))
        cid = call("/ops/count", {"name": "Stress", "source": {"kind": "list", "csv": "Latitude,Longitude,Address\n" + rows}})["id"]
        st = call(f"/ops/count/{cid}/wave", {"crews": crews})
        assert st["visits"], "no homes were sent out"
        said, took, errors, lock = {}, [], {}, threading.Lock()

        def crew(n):
            r = random.Random(n)
            for h in [h for s in st["visits"] if s["crew"] == n for h in s["homes"]]:
                v = {"id": str(uuid.uuid4()), "home": h["id"], "level": r.choice(LEVELS), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                while True:                                   # a phone keeps a result until the server says it has it
                    t = time.time()
                    try:
                        call(f"/ops/count/{cid}/visits", {"visits": [v]})
                        break
                    except urllib.error.HTTPError as ex:
                        why = f"HTTP {ex.code}"
                        if ex.code < 500 and ex.code != 429:
                            raise
                    except (urllib.error.URLError, OSError) as ex:
                        why = type(ex).__name__
                    with lock:
                        errors[why] = errors.get(why, 0) + 1
                    time.sleep(0.3 if not why.startswith("HTTP 429") else 3)
                with lock:
                    took.append(time.time() - t)
                    said[h["id"]] = v["level"]
                time.sleep(r.random() * 0.4)

        ts = [threading.Thread(target=crew, args=(n + 1,)) for n in range(crews)]
        t0 = time.time()
        for t in ts:
            t.start()
        back = []
        for _ in range(kills):
            time.sleep(1.2 + rng.random())
            srv.send_signal(signal.SIGKILL)
            srv.wait()
            srv, up = start(d)
            back.append(up)
        for t in ts:
            t.join()
        spent = time.time() - t0
        got = {h["id"]: h["outcome"] for s in call(f"/ops/count/{cid}")["visits"] for h in s["homes"]}
        log = [json.loads(x) for x in open(f"{d}/count/{cid}/log.jsonl") if x.strip()]
        ids = [e["id"] for e in log if e["e"] == "visit"]
        srv.terminate()
        srv.wait()
    took.sort()
    print(f"{crews} crews, {len(said)} homes, server killed {kills} times, back in {', '.join(f'{b:.1f}' for b in back)} s")
    print(f"all results in after {spent:.0f} s; saving one took {1000 * took[len(took) // 2]:.0f} ms (middle), {1000 * took[int(len(took) * .95)]:.0f} ms (95 in 100)")
    print(f"tries that failed and were sent again: {errors or 'none'}")
    lost = [h for h in said if got.get(h) is None]
    wrong = [h for h in said if got.get(h) != said[h]]
    print(f"lost {len(lost)}, changed {len(wrong) - len(lost)}, twice in the log {len(ids) - len(set(ids))}")
    return 1 if wrong or len(ids) != len(set(ids)) else 0


if __name__ == "__main__":
    sys.exit(main())
