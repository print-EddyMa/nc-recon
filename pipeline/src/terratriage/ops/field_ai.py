"""A suggested FEMA level for a field photo, from Claude.

Optional and advisory: it pre-selects a button in the capture screen; the
person still chooses and the person's choice is what is filed. Gated like the
Brief (`sitbrief.ai_status`): it needs ANTHROPIC_API_KEY, a server that is
not offline, and the anthropic package.

Claude sees only the re-encoded photo (no EXIF, no location, no name, no
notes). The answer is one of FEMA's five levels or "cannot tell", with one
short sentence saying what in the photo supports it.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Any

from .analyze.classes import FEMA

MODEL = os.environ.get("NCR_FIELD_AI_MODEL", "claude-opus-5-5")
CHOICES = (*FEMA, "cannot_tell")

SYSTEM = """You help a county damage-assessment inspector rate one building from one photo, on FEMA's five
Individual Assistance damage levels (FEMA Preliminary Damage Assessment Guide):

- no_damage: no visible damage to the structure.
- affected: cosmetic damage only, such as missing shingles, siding or gutters, broken windows; the home is livable.
- minor: repairable non-structural damage, such as roof covering damage over a larger area, several broken windows,
  water below the first floor's living space, damage to a garage or porch.
- major: structural damage or substantial failure of structural elements (walls, floors, foundation, roof framing),
  or water that reached the living space well above the floor; the home is not livable without significant repair.
- destroyed: total loss; the structure is not economically repairable, collapsed, burned out, swept off its
  foundation, or only debris remains.

Rate only what the photo shows. If the photo does not show the building clearly enough (interior only, too dark,
too far, not a building), answer cannot_tell. Never guess a level the photo does not support. The reason is one
plain sentence about what you see, under 25 words."""

SCHEMA = {
    "type": "object",
    "properties": {
        "level": {"type": "string", "enum": list(CHOICES)},
        "reason": {"type": "string"},
    },
    "required": ["level", "reason"],
    "additionalProperties": False,
}


def status() -> tuple[bool, str | None]:
    from .sitbrief import ai_status

    return ai_status()


def suggest(jpeg: bytes, client=None) -> dict[str, Any]:
    """{"level", "reason", "model"} or {"error"}. Never raises."""
    ok, why = status()
    if client is None and not ok:
        return {"error": f"suggestions are off: {why}"}
    try:
        if client is None:
            import anthropic  # lazy: the app runs without it

            client = anthropic.Anthropic(timeout=45.0, max_retries=1)
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=2000,
            system=SYSTEM,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.standard_b64encode(jpeg).decode()}},
                {"type": "text", "text": "Rate the building in this photo."},
            ]}],
        )
        if resp.stop_reason in ("refusal", "max_tokens"):
            return {"error": f"no suggestion ({resp.stop_reason})"}
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), None)
        data = json.loads(text or "{}")
        level = data.get("level")
        if level not in CHOICES:
            return {"error": "no suggestion"}
        return {"level": level, "reason": str(data.get("reason") or "")[:200],
                "model": getattr(resp, "model", None) or MODEL}
    except Exception as e:  # noqa: BLE001  a suggestion is never worth an error page
        sc = getattr(e, "status_code", None)
        return {"error": type(e).__name__ + (f" (HTTP {sc})" if sc else "")}
