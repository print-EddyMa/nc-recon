"""M2 (flood and landslide model): area shares, levels, wiring, review routing. Offline."""
from __future__ import annotations

import json

import numpy as np
import pytest

from terratriage.ops import hazards as hz
from terratriage.ops import pipeline as pl
from terratriage.ops.analyze import channels
from terratriage.ops.analyze.fusion import decide
from terratriage.ops.model import flood

BASE = np.array([0.93, 0.055, 0.015])


def _pred(*p):
    return {"probs": list(p), "detail": {"model": flood.TAG}}


@pytest.fixture
def replace(monkeypatch):
    """The mode it was tested in, and did not earn: it stands in for E1 and E2."""
    monkeypatch.setitem(pl.rules()["channels"]["M2"], "mode", "replace")


def _chs(pred):
    chs = [channels.Channel("E1", True, np.array([.01, .01, .01, .07, .9]), 1.0),
           channels.Channel("E2", True, np.array([.05, .1, .2, .3, .35]), 0.6)]
    pl.add_m2(chs, pred, "")
    return chs


def test_area_share_follows_the_scores_and_stays_near_training():
    hit = np.tile([0.01, 0.09, 0.90], (400, 1))
    miss = np.tile([0.90, 0.08, 0.02], (400, 1))
    q = flood.area_probs(np.vstack([hit, miss]), BASE)
    assert q[:400, 2].mean() > 0.8 and q[400:, 0].mean() > 0.9
    alone = flood.area_probs(hit[:1], BASE)          # one building barely moves the share
    assert alone[0, 2] < q[0, 2]
    assert np.allclose(q.sum(1), 1) and len(flood.area_probs(np.zeros((0, 3)), BASE)) == 0


@pytest.mark.parametrize("p3,level", [((.9, .06, .04), "no_damage"), ((.2, .7, .1), "minor"),
                                      ((.2, .1, .7), "destroyed"), ((.35, .45, .2), "minor")])
def test_call_is_the_likeliest_outcome_and_probabilities_survive_fusion(replace, p3, level):
    v = decide(_chs(_pred(*p3)))
    assert v.to_props()["damage_level"] == level
    assert np.allclose([v.probs[0], v.probs[1:4].sum(), v.probs[4]], p3, atol=2e-3)
    assert v.confidence == pytest.approx(max(p3), abs=2e-3)


def test_the_old_classifier_and_pixel_change_lose_their_vote(replace):
    chs = _chs(_pred(.9, .06, .04))
    assert chs[0].unavailable_reason == "REPLACED_BY_M2" and chs[1].weight == 0.0
    v = decide(chs)
    assert not v.needs_review            # replaced on purpose is not missing evidence


def test_no_usable_chip_keeps_the_old_evidence():
    chs = _chs(None)
    assert chs[0].available and chs[1].weight == 0.6 and not chs[-1].available


def test_damage_and_doubtful_no_damage_go_to_a_person(replace):
    assert "DAMAGED_LEVEL_NOT_SET" in decide(_chs(_pred(.2, .7, .1))).review_reasons
    assert any(r.startswith("POSSIBLE_DAMAGE_") for r in decide(_chs(_pred(.7, .2, .1))).review_reasons)
    assert any(r.startswith("UNCALIBRATED_SEVERE") for r in decide(_chs(_pred(.1, .1, .8))).review_reasons)


def test_second_look_never_changes_a_call_only_who_checks_it():
    low = [channels.Channel("E1", True, np.array([.9, .05, .03, .01, .01]), 1.0),
           channels.Channel("E2", True, np.array([.6, .2, .1, .05, .05]), 0.6)]
    alone = decide(list(low))
    chs = list(low)
    pl.add_m2(chs, _pred(.4, .4, .2), "")
    v = decide(chs)
    assert np.allclose(v.probs, alone.probs) and v.to_props()["damage_level"] == "no_damage"
    assert "POSSIBLE_DAMAGE_0.60" in v.review_reasons and not any("POSSIBLE" in r for r in alone.review_reasons)
    chs = list(low)
    pl.add_m2(chs, _pred(.9, .06, .04), "")
    assert decide(chs).review_reasons == alone.review_reasons


def _run(levels):
    fs = [{"properties": {"damage_level": lv, "evidence": [{"id": "E1"}], "review_reasons": [], "needs_review": False,
                          "damage_probs": {"no_damage": 1.0}}} for lv in levels]
    return {"features": fs, "properties": {"counts": {"no_damage": 1}, "n_needs_review": 0}}


def test_second_look_on_an_existing_run_is_repeatable_and_leaves_calls_alone():
    from terratriage.ops.analyze.second_look import apply

    fc = _run(["no_damage", "destroyed", None, "affected", "no_damage"])
    fc["features"][2]["properties"]["needs_review"] = True       # never read: not part of the count
    preds = [_pred(.5, .3, .2), _pred(.1, .1, .8), _pred(.9, .05, .05), None]
    assert apply(fc, preds, .25) == 1
    first = json.dumps(fc)
    assert apply(fc, preds, .25) == 0 and json.dumps(fc) == first
    p = [f["properties"] for f in fc["features"]]
    assert [q["damage_level"] for q in p] == ["no_damage", "destroyed", None, "affected", "no_damage"]
    assert [q["needs_review"] for q in p] == [True, False, True, False, False]
    assert p[0]["damage_signal"] == .5 and p[4]["damage_signal"] is None
    assert fc["properties"]["n_needs_review"] == 1 and fc["properties"]["counts"] == {"no_damage": 1}
    with pytest.raises(ValueError):
        apply(fc, preds[:2], .25)


def test_split_work_comes_back_in_order(monkeypatch):
    from terratriage.ops.analyze import parts

    monkeypatch.setenv("NCR_WORKERS", "3")
    assert parts.in_parts(list, list(range(200))) == list(range(200))
    assert parts.in_parts(list, [1, 2]) == [1, 2] and parts.in_parts(list, []) == []


def test_only_north_carolina_floods_and_missing_weights_are_never_fatal(monkeypatch, tmp_path):
    w: list[str] = []
    assert "M2" in hz.channels_for(["riverine_flood"]) and "M2" not in hz.channels_for(["wildfire"])
    assert pl.m2_for_area({"M2"}, "TX", "a", "b", [], w) == (None, "NOT_APPLICABLE_FOR_HAZARD") and not w

    def gone(tag="x"):
        raise FileNotFoundError("ncrecon-flood-v1.npz")

    monkeypatch.setattr(flood, "load", gone)
    photos = {"pre": {"source": "nc_2020_2023"}, "post": {"source": "maxar"}}
    (tmp_path / "imagery.json").write_text(json.dumps(photos))
    pre = str(tmp_path / "pre.tif")
    assert pl.m2_for_area({"M2"}, "NC", pre, "b", [], w) == (None, "M2_OTHER_IMAGERY") and not w
    photos["post"]["source"] = "eri"
    (tmp_path / "imagery.json").write_text(json.dumps(photos))
    assert pl.m2_for_area({"M2"}, "NC", pre, "b", [], w) == (None, "M2_WEIGHTS_MISSING") and "weights not found" in w[0]


def test_train_and_load_round_trip(tmp_path, monkeypatch):
    pytest.importorskip("sklearn")
    monkeypatch.setattr(flood, "MODEL_DIR", str(tmp_path))
    from terratriage.ops.model import fetch_encoder

    monkeypatch.setattr(fetch_encoder, "encoder_path", lambda: "x")
    rng = np.random.default_rng(0)
    y = np.repeat([0, 1, 2], 60)
    X = rng.normal(size=(180, 3)) + np.eye(3)[y] * 6.0
    flood.train(X, y, {"label_source": "test"}, BASE)
    h = flood.load()
    assert h["card"]["prior_n"] == flood.PRIOR_N
    assert (flood.scores(h["params"], X).argmax(1) == y).mean() > 0.8
