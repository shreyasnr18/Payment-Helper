"""Voice RAG, speaker verification (IAM), anti-spoof, and sick-voice tolerance."""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any

_RULEBOOK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "rulebook",
    "voice_commands.json",
)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def load_voice_commands() -> list[dict[str, Any]]:
    try:
        with open(_RULEBOOK_PATH, "r", encoding="utf-8") as f:
            return list(json.load(f).get("commands", []))
    except Exception:
        return []


def check_anti_spoof(metrics: dict[str, Any]) -> tuple[bool, str]:
    """Heuristic AI-voice / modulator / replay spoof gate (evaluated on voiced frames only)."""
    if not metrics:
        return False, "MISSING_ACOUSTIC_METRICS"
    voiced = int(metrics.get("voiced_frames", 10))
    if voiced < 4:
        return False, "NO_VOICE_DETECTED"
    flatness = float(metrics.get("spectral_flatness", 0.2))
    jitter = float(metrics.get("pitch_jitter", 0.03))
    hf_ratio = float(metrics.get("hf_rolloff_ratio", 0.25))
    zcr_var = float(metrics.get("zcr_variance", 0.02))

    if flatness > 0.82:
        return False, "SPOOF_SYNTHETIC_FLATNESS"
    if hf_ratio > 0.86:
        return False, "SPOOF_SYNTHETIC_SPECTRUM"
    if jitter < 0.0015 and zcr_var < 0.0008:
        return False, "SPOOF_FLAT_MODULATOR"
    return True, "HUMAN_LIVE_OK"


def verify_speaker_identity(
    enrolled_vector: list[float],
    live_vector: list[float],
    acoustic_metrics: dict[str, Any] | None = None,
    *,
    strict_threshold: float = 0.86,
    sick_grace_threshold: float = 0.74,
) -> dict[str, Any]:
    """Verify speaker identity with anti-spoof gate and sick-voice tolerance band."""
    live_ok, spoof_reason = check_anti_spoof(acoustic_metrics or {})
    if not live_ok:
        return {
            "authorized": False,
            "mode": "BLOCKED_SPOOF",
            "similarity": 0.0,
            "reason": spoof_reason,
        }

    sim = _cosine_similarity(enrolled_vector, live_vector)
    if sim >= strict_threshold:
        return {
            "authorized": True,
            "mode": "VERIFIED_PRIMARY",
            "similarity": round(sim, 4),
            "reason": "SPEAKER_MATCH",
        }
    if sim >= sick_grace_threshold:
        return {
            "authorized": True,
            "mode": "VERIFIED_SICK_GRACE",
            "similarity": round(sim, 4),
            "reason": "SICK_VOICE_TOLERANCE_MATCH",
        }
    return {
        "authorized": False,
        "mode": "DENIED_SPEAKER",
        "similarity": round(sim, 4),
        "reason": "VOICEPRINT_MISMATCH",
    }


def retrieve_voice_command(transcript: str) -> dict[str, Any]:
    """Voice RAG: retrieve best canonical intent & parameters from rulebook."""
    clean = re.sub(r"[^a-z0-9\s]", " ", (transcript or "").lower()).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean:
        return {"matched": False, "intent": "NONE", "score": 0.0}

    tokens = set(clean.split())
    best: dict[str, Any] | None = None
    best_score = 0.0
    for cmd in load_voice_commands():
        for phrase in cmd.get("phrases", []):
            p_clean = phrase.lower().strip()
            if p_clean in clean:
                score = 0.92 + (len(p_clean) / max(len(clean), 1)) * 0.08
            else:
                p_tokens = set(p_clean.split())
                overlap = len(tokens & p_tokens)
                score = overlap / max(len(p_tokens), 1) * 0.85
            if score > best_score:
                best_score = score
                best = cmd

    if not best or best_score < 0.45:
        return {"matched": False, "intent": "UNKNOWN", "score": round(best_score, 3), "transcript": clean}

    value = ""
    if best["action"] == "lookup_utr":
        m = re.search(r"\b\d{6,16}\b", clean)
        value = m.group(0) if m else clean
    elif best["action"] == "fill_field":
        for p in best.get("phrases", []):
            if p in clean:
                value = clean.split(p, 1)[1].strip()
                break

    return {
        "matched": True,
        "intent": best["intent"],
        "action": best["action"],
        "target": best["target"],
        "value": value,
        "score": round(best_score, 3),
        "transcript": clean,
    }
