"""Recent-event suggestions for the Assess screen (collect/incidents.py).

  GET /ops/suggestions?state=NC   storm-report clusters, FEMA declarations,
                                  NOAA imagery flights and news headlines

Public information only (no building-level data), so it needs no key.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/ops", tags=["ops"])


@router.get("/suggestions")
def suggestions(state: str = Query("NC", min_length=2, max_length=2)):
    from .collect import incidents

    if not re.fullmatch(r"[A-Z]{2}", state) or state not in incidents.BOXES:
        raise HTTPException(400, "suggestions cover NC for now")
    return incidents.cached(state)


def warm() -> None:
    """Start the first fetch at server start, so the first visitor does not wait."""
    from .collect import incidents

    import threading

    threading.Thread(target=lambda: incidents.cached("NC", wait_s=0), daemon=True, name="suggest-warm").start()
