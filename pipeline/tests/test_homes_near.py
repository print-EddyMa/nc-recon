"""Homes around a point: never short without saying so."""
import pytest

from terratriage.ops import field, survey


def _nsi(fd, x, y, occ="RES1-1SWB", zone="X"):
    return {"fd_id": fd, "x": x, "y": y, "occtype": occ, "firmzone": zone}


@pytest.fixture
def loaded(monkeypatch):
    cell = (int(-82.0 // field.CELL), int(35.7 // field.CELL))
    b = {"kind": "baseline", "fd_id": 1, "lon": -82.0, "lat": 35.7, "occupancy": "RES1-1SWB", "zone": "AE"}
    monkeypatch.setattr(field, "_build_index", lambda: {"cells": {cell: [b]}})


def test_a_circle_over_the_county_line_gets_both_sides(loaded, monkeypatch):
    monkeypatch.setattr(survey, "_inventory", lambda bbox, wait: [
        _nsi(1, -82.0, 35.7, zone="AE"), _nsi(2, -82.001, 35.701), _nsi(3, -82.0, 35.7, occ="COM1"), _nsi(4, -82.2, 35.7)])
    homes, note = survey.homes_near(-82.0, 35.7, 1)
    assert [h[0] for h in homes] == ["fd:1", "fd:2"] and homes[0][4] > homes[1][4]
    assert "did not answer" not in note and "flood zones" in note


def test_when_the_inventory_is_down_the_list_says_what_may_be_missing(loaded, monkeypatch):
    monkeypatch.setattr(survey, "_inventory", lambda bbox, wait: None)
    homes, note = survey.homes_near(-82.0, 35.7, 1)
    assert [h[0] for h in homes] == ["fd:1"] and "missing" in note and "flood zones" not in note
    with pytest.raises(ValueError, match="did not answer"):
        survey.gather({"kind": "place", "lon": -80.0, "lat": 35.0, "miles": 1})


def test_a_hanging_inventory_does_not_hold_up_a_loaded_county(loaded, monkeypatch, tmp_path):
    import threading
    import time

    from terratriage.ops.collect import base

    free = threading.Event()
    monkeypatch.setattr(base, "OPS_CACHE", str(tmp_path))
    monkeypatch.setattr(base, "http_json", lambda *a, **k: free.wait(20) and {"features": []})
    monkeypatch.setattr(survey, "_inv_rest", 0.0)
    t = time.time()
    homes, note = survey.homes_near(-82.0, 35.7, 1.234)
    free.set()
    assert time.time() - t < 5 and len(homes) == 1 and "did not answer" in note


def test_a_copy_without_the_models_says_how_to_add_them(monkeypatch):
    from terratriage.ops import jobs
    from terratriage.ops.plan.events import load_events

    monkeypatch.setattr(jobs, "can_read_imagery", lambda: False)
    with pytest.raises(ValueError, match="run.sh --models"):
        jobs.submit(next(iter(load_events())), "Here", -82.0, 35.7)
