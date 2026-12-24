"""The packages routes share are loaded before the first request, so first
requests that arrive together cannot leave one half imported."""
import os
import subprocess
import sys

PIPELINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_shared_packages_load_at_startup():
    code = ("import sys, server; server._load_shared(); "
            "print(all(m in sys.modules for m in ('shapely.geometry', 'shapely.ops', 'pyproj', 'rasterio.warp', "
            "'terratriage.ops.disseminate.aggregate')))")
    r = subprocess.run([sys.executable, "-c", code], cwd=PIPELINE, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    assert r.stdout.strip().endswith("True")


def test_startup_runs_it_first():
    import inspect

    import server
    body = inspect.getsource(server._lifespan)
    assert body.index("_load_shared()") < body.index("_recover_after_restart()")
