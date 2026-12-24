"""Per-building work, split over a few processes.

`in_parts(fn, polys, ...)` calls fn on consecutive slices of `polys` and joins
the lists in order. Buildings do not depend on each other, so the result is the
same as one call over all of them; it only arrives sooner."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from typing import Any, Callable

MIN_ITEMS = 150          # below this, starting processes costs more than it saves


def workers() -> int:
    v = os.environ.get("NCR_WORKERS", "").strip()
    return max(1, int(v)) if v.isdigit() else max(1, min(4, (os.cpu_count() or 2) - 1))


def in_parts(fn: Callable[..., list], polys: list, *args: Any) -> list:
    """fn(polys_slice, *args) over slices, joined in order. fn must be a module-level function."""
    n = workers()
    if n == 1 or len(polys) < MIN_ITEMS:
        return fn(polys, *args)
    step = -(-len(polys) // n)
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        jobs = [pool.submit(fn, polys[i:i + step], *args) for i in range(0, len(polys), step)]
        return [x for j in jobs for x in j.result()]
