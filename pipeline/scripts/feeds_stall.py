"""Do crews' results still save while every outside source hangs?

    python scripts/feeds_stall.py

In a disaster a federal site often accepts the connection and never answers,
which is worse than being down. This sends every outside call of a real server
to a socket that does exactly that, has map viewers ask for feeds the whole
time, and measures how long a crew's result takes to save."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid

import count_stress as cs

FEEDS = ["/feed/nws", "/feed/nwps", "/feed/usgs_water", "/feed/alerts", "/feed/ero", "/feed/tfr", "/feed/fires", "/feed/fiman", "/feed/power",
         "/feed/shelters", "/feed/nhc", "/feed/drivenc_closures", "/feed/drivenc_cameras", "/feed/aircraft", "/ops/geocode?q=Asheville",
         "/ops/coverage?lon=-82.4&lat=35.6"]


def main():
    hole = socket.create_server(("127.0.0.1", 0), backlog=512)
    held = []

    def swallow():
        while True:
            held.append(hole.accept()[0])
    threading.Thread(target=swallow, daemon=True).start()
    proxy = f"http://127.0.0.1:{hole.getsockname()[1]}"
    os.environ.update(HTTPS_PROXY=proxy, HTTP_PROXY=proxy, NO_PROXY="127.0.0.1,localhost")
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    with tempfile.TemporaryDirectory() as d:
        for sub in ("count", "field", "ops", "cache", "truth", "labels", "baseline", "recovery"):
            os.makedirs(f"{d}/{sub}")
        srv, up = cs.start(d)
        print(f"server up in {up:.1f} s with every outside source hanging")
        rows = "\n".join(f"{35.5 + i % 63 * .001:.6f},{-82.4 + i // 63 * .001:.6f},{i} Main St" for i in range(4000))
        cid = cs.call("/ops/count", {"name": "Stall", "source": {"kind": "list", "csv": "Latitude,Longitude,Address\n" + rows}})["id"]
        homes = [h["id"] for s in cs.call(f"/ops/count/{cid}/wave", {"crews": 4})["visits"] for h in s["homes"]]
        stop, asked = time.time() + 40, [0]

        def planner(n):         # someone moving the circle about while the building list hangs
            i = 0
            while time.time() < stop:
                i += 1
                body = json.dumps({"kind": "place", "lon": -82.4 + n * .01, "lat": 35.0 + i * .01, "miles": 1}).encode()
                t = time.time()
                try:
                    urllib.request.urlopen(urllib.request.Request(cs.BASE + "/ops/count/preview", body, {"Content-Type": "application/json"}), timeout=60).read()
                except (urllib.error.URLError, OSError):
                    pass
                plans.append(time.time() - t)
        plans = []
        for n in range(20):
            threading.Thread(target=planner, args=(n,), daemon=True).start()

        def viewer(n):
            while time.time() < stop:
                asked[0] += 1
                try:
                    urllib.request.urlopen(cs.BASE + FEEDS[(n + asked[0]) % len(FEEDS)], timeout=60).read()
                except (urllib.error.URLError, OSError):
                    time.sleep(0.2)
        for n in range(80):
            threading.Thread(target=viewer, args=(n,), daemon=True).start()
        time.sleep(3)
        took = []
        for h in homes:
            if time.time() > stop:
                break
            t = time.time()
            try:
                cs.call(f"/ops/count/{cid}/visits", {"visits": [{"id": str(uuid.uuid4()), "home": h, "level": "major", "at": "2026-12-31T00:00:00Z"}]}, timeout=30)
                took.append(time.time() - t)
            except (urllib.error.URLError, OSError):
                took.append(99.0)
            time.sleep(0.6)
        srv.kill()
        srv.wait()
    took.sort()
    print(f"{len(plans)} lists asked for by 20 planners, slowest answer {max(plans, default=0):.0f} s")
    bad = sum(t > 2 for t in took)
    print(f"{asked[0]} feed requests from 80 viewers; {len(took)} results sent, middle {1000 * took[len(took) // 2]:.0f} ms, slowest "
          f"{'never answered' if took[-1] == 99 else f'{took[-1]:.1f} s'}, over 2 s: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
