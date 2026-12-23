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
