"""Homes around a point: never short without saying so."""
import pytest

from terratriage.ops import field, survey


def _nsi(fd, x, y, occ="RES1-1SWB", zone="X"):
    return {"properties": {"fd_id": fd, "x": x, "y": y, "occtype": occ, "firmzone": zone}}


@pytest.fixture
def loaded(monkeypatch):
    cell = (int(-82.0 // field.CELL), int(35.7 // field.CELL))
    b = {"kind": "baseline", "fd_id": 1, "lon": -82.0, "lat": 35.7, "occupancy": "RES1-1SWB", "zone": "AE"}
    monkeypatch.setattr(field, "_build_index", lambda: {"cells": {cell: [b]}})


def test_a_circle_over_the_county_line_gets_both_sides(loaded, monkeypatch):
    monkeypatch.setattr(survey, "_inventory", lambda bbox: [
        _nsi(1, -82.0, 35.7, zone="AE"), _nsi(2, -82.001, 35.701), _nsi(3, -82.0, 35.7, occ="COM1"), _nsi(4, -82.2, 35.7)])
    homes, note = survey.homes_near(-82.0, 35.7, 1)
    assert [h[0] for h in homes] == ["fd:1", "fd:2"] and homes[0][4] > homes[1][4]
    assert "could not be reached" not in note


def test_when_the_inventory_is_down_the_list_says_what_may_be_missing(loaded, monkeypatch):
    def down(bbox):
        raise OSError("down")
    monkeypatch.setattr(survey, "_inventory", down)
    homes, note = survey.homes_near(-82.0, 35.7, 1)
    assert [h[0] for h in homes] == ["fd:1"] and "missing" in note
    with pytest.raises(ValueError, match="did not answer"):
        survey.gather({"kind": "place", "lon": -80.0, "lat": 35.0, "miles": 1})
