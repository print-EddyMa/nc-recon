"""What a person reads in an export never contains an internal code."""
import re

from terratriage.ops.disseminate import words

CODE = re.compile(r"[A-Z]{2,}_[A-Z]")


def test_review_reasons_in_words_once_each():
    w = words.review(["LOW_CONFIDENCE_0.48", "LOW_CONFIDENCE_0.31", "KEY_CHANNEL_E1_UNAVAILABLE",
                      "UNCALIBRATED_SEVERE_CALL_DESTROYED", "NONADJACENT_NO_DAMAGE_VS_MAJOR"])
    assert w.count("low confidence") == 1 and "the photo classifier could not be used" in w
    assert not CODE.search(w)
    assert words.review(None) == ""


def test_missing_evidence():
    assert words.missing("E5", "NO_WSE_SOURCE_ON_REACH") == "flood depth: no flood gauge on this reach"
    assert words.missing("E4", "NOT_APPLICABLE_FOR_HAZARD") is None
    assert not CODE.search(words.missing("E9", "SOMETHING_NEW_HERE") or "")


def test_photo_ages_and_warnings():
    assert "98 to 248 days" in words.pair("POST_IMAGE_98-248D_AFTER_INCIDENT")
    assert words.pair("POST_IMAGE_9D_AFTER_INCIDENT") is None
    assert words.pair("AERIAL_ORTHO_GEOMETRY_UNRECORDED") is None
    assert words.warning("70 NSI structure points have no footprint in any source (x)").startswith("70 buildings on record")


def test_dates_and_times():
    assert words.dates("2025-01-01..2025-05-31") == "Jan to May 2025"
    assert words.dates("2024-10-06") == "Oct 6, 2024"
    assert words.dates(None) == "date unknown"
    assert words.when("2026-12-23T23:32:48Z") == "Dec 23, 2026, 6:32 PM ET"


def test_every_run_warning_reads_as_a_sentence_or_not_at_all():
    out = [words.warning(w) for w in (
        "USACE NSI unavailable (404 from https://x): no occupancy/foundation data; flood depth (E5) unavailable",
        "pre/post images misaligned (residual 1.38 px > 1 px): change signal (E2) switched off",
        "flood model (M2): 970 of 974 buildings scored", "flood model (M2): 974 of 974 buildings scored",
        "flood model (M2) unavailable: weights not found (/x/y.npz)",
        "flood depth (E5) from 1 published crest(s): NCEM", "NCEM peak stage: Ivy River (NCEM): vertical datum")]
    assert out[3] is None and out[5] is None and out[6] is None
    for t in filter(None, out):
        assert not re.search(r"\b[EM][1-9]\b|https?:|\.npz|NSI", t), t


def test_flood_figures_always_carry_their_measured_accuracy():
    assert "1 in 9" in words.flood_note(["riverine_flood", "wind"]) and "1 in 9" in words.flood_note(["landslide"])
    assert words.flood_note(["wildfire"]) == "" and words.flood_note(None) == ""
