"""Tier classifier - assign quality tier to tokens."""
from __future__ import annotations
import re
from typing import Dict

# Simple heuristics for tier assignment
MOSTLY_ALPHA = re.compile(r"^[a-zA-Z''\-]+$")
ALPHANUMERIC = re.compile(r"^[a-zA-Z0-9''\-]+$")
LONG_DIGIT_RUN = re.compile(r"\d{4,}")
EXCESSIVE_REPEAT = re.compile(r"(.)\1{3,}")


def classify_tier(token: str, source_id: str, source_tier_map: Dict[str, str]) -> str:
    """Assign a quality tier based on source and token characteristics."""
    if source_id in source_tier_map:
        return source_tier_map[source_id]

    # Fallback heuristics
    if MOSTLY_ALPHA.match(token) and len(token) <= 30:
        return "tier_1_lexicon"
    if ALPHANUMERIC.match(token) and not LONG_DIGIT_RUN.search(token):
        return "tier_3_web_clean"
    if EXCESSIVE_REPEAT.search(token):
        return "tier_5_noisy"
    return "tier_4_web_longtail"


def build_source_tier_map(norm_rules: dict) -> Dict[str, str]:
    """Build source_id -> tier mapping from config."""
    result = {}
    tier_cfg = norm_rules.get("tier_assignment", {})
    for tier_name, tier_info in tier_cfg.items():
        for sid in tier_info.get("sources", []):
            result[sid] = tier_name
    return result
