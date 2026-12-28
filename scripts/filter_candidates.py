#!/usr/bin/env python3
"""Deterministic metadata gate for ReChord/BitChord add-on candidates.

This script classifies repository metadata only. It never fetches source code,
executes third-party code, approves providers, or publishes catalog entries.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUT_PATH = ROOT / "catalog" / "candidates.json"

TARGETS = {
    "rechord": re.compile(r"\brechord\b", re.IGNORECASE),
    "bitchord": re.compile(r"\bbitchord\b", re.IGNORECASE),
}
ADDON_SIGNAL = re.compile(
    r"\b(?:add[\s_-]?on|plugin|extension|provider|music source|audio source|"
    r"source module|resolver|manifest)\b",
    re.IGNORECASE,
)
CLIENT_ONLY_SIGNAL = re.compile(
    r"firmware|desktop client|music player|audio player|music app|"
    r"android app|ios app|media player",
    re.IGNORECASE,
)


def classify_addon(candidate):
    name = str(candidate.get("fullName", ""))
    description = str(candidate.get("description", ""))
    text = f"{name} {description}"
    targets = [key for key, pattern in TARGETS.items() if pattern.search(text)]
    has_addon_signal = bool(ADDON_SIGNAL.search(text))
    client_only = bool(CLIENT_ONLY_SIGNAL.search(text)) and not has_addon_signal

    if not targets:
        return {
            "triageEligibility": "low_signal",
            "clientTargets": [],
            "filterReasons": ["No explicit ReChord or BitChord mention in repository name/description."],
            "filterScore": 0,
        }
    if client_only:
        return {
            "triageEligibility": "low_signal",
            "clientTargets": targets,
            "filterReasons": ["Looks like a client/player/firmware project rather than an add-on."],
            "filterScore": 1,
        }
    if not has_addon_signal:
        return {
            "triageEligibility": "low_signal",
            "clientTargets": targets,
            "filterReasons": ["Target client is mentioned, but no explicit add-on/provider signal was found."],
            "filterScore": 2,
        }

    score = 5 + len(targets) * 2
    if re.search(r"add[\s_-]?on|plugin|extension", text, re.IGNORECASE):
        score += 2
    return {
        "triageEligibility": "eligible",
        "clientTargets": targets,
        "filterReasons": ["Explicit target-client mention and add-on/provider signal found in repository name/description."],
        "filterScore": score,
    }


AUDIO_SIGNAL = re.compile(r"\b(?:audio|music|flac|recordings?)\b", re.IGNORECASE)
API_SIGNAL = re.compile(r"\b(?:api|catalog|dataset|archive)\b", re.IGNORECASE)
RIGHTS_SIGNAL = re.compile(r"\b(?:creative commons|public domain|open[ -]licen[cs]ed|cc0|cc[ -]by)\b", re.IGNORECASE)


def classify(candidate):
    result = classify_addon(candidate)
    text = f"{candidate.get('fullName', '')} {candidate.get('description', '')}"
    independent = bool(
        not result["clientTargets"]
        and AUDIO_SIGNAL.search(text)
        and API_SIGNAL.search(text)
        and RIGHTS_SIGNAL.search(text)
        and not CLIENT_ONLY_SIGNAL.search(text)
    )
    # Separate metadata lead only: never grant existing add-on triage eligibility.
    result["independentReview"] = "metadata_lead" if independent else "not_identified"
    return result


def main():
    data = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    candidates = data.get("candidates", [])
    if not isinstance(candidates, list):
        raise ValueError("candidate catalog must contain a candidates array")
    eligible = 0
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        candidate.update(classify(candidate))
        eligible += candidate["triageEligibility"] == "eligible"
    INPUT_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Metadata gate: {eligible} eligible; {len(candidates) - eligible} retained as low-signal.")
    print("All candidates remain unreviewed; no provider was approved or published.")


if __name__ == "__main__":
    main()
