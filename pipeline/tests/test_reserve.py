"""A hanging federal site must not stop a crew from saving a result."""
import asyncio
import os
import sys
import threading
import time

from terratriage.ops import guard

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_crew_routes():
    c = "/ops/count/" + "a" * 32
    for p in ("/health", "/ops/me", c, c + "/visits", c + "/homes", c + "/import", c + "/close", "/ops/field/reports"):
        assert guard.crew_work(p), p
    for p in ("/feed/nws", "/ops/geocode", "/ops/count", "/ops/count/preview", c + "/list.html", "/ops/field/suggest", "/"):
        assert not guard.crew_work(p), p
    assert guard.OTHERS + 20 <= guard.THREADS


def test_crews_get_through_when_everyone_else_waits():
    async def run():
        go = asyncio.Event()

        async def app(scope, receive, send):
            if scope["path"] == "/feed/x":
                await go.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})
        r = guard.Reserve(app, others=2, wait_s=0.05)

        async def ask(path):
            got = []

            async def send(m):
                got.append(m)
            await r({"type": "http", "path": path}, None, send)
            return got[0]["status"]
        stuck = [asyncio.create_task(ask("/feed/x")) for _ in range(2)]
        await asyncio.sleep(0.01)
        assert await ask("/ops/areas") == 503                      # full: an honest answer, soon
        assert await ask("/ops/count/abc/visits") == 200           # a crew goes straight through
        go.set()
        assert await asyncio.gather(*stuck) == [200, 200]
        assert await ask("/ops/areas") == 200                      # and the room comes back
    asyncio.run(run())


def test_a_hanging_feed_is_asked_once_and_the_old_copy_is_served(monkeypatch):
    import server
    let_go, asked = threading.Event(), []

    def hang(name):
        asked.append(name)
        let_go.wait(5)
        raise OSError("down")
    monkeypatch.setattr(server, "_composed", hang)
    monkeypatch.setattr(server, "_FEED_WAIT_S", 0.05)
    for d in (server._FEED_CACHE, server._FEED_FAILED):
        d.pop("fiman", None)
    a = server.feed("fiman")
    b = server.feed("fiman")
    assert a.headers["x-stale"] == b.headers["x-stale"] == "miss" and asked == ["fiman"]
    let_go.set()
    for _ in range(100):
        if "fiman" in server._FEED_FAILED:
            break
        time.sleep(0.02)
    server._FEED_CACHE["fiman"] = (time.time() - 4000, b"old", "application/geo+json")
    c = server.feed("fiman")
    assert c.body == b"old" and c.headers["x-stale"] == "1" and asked == ["fiman"]   # left alone for a minute
    for d in (server._FEED_CACHE, server._FEED_FAILED):
        d.pop("fiman", None)
