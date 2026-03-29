"""Normalizer - Unicode NFKC, canonical key, hash."""
from __future__ import annotations
import hashlib
import re
import unicodedata
from typing import Tuple


CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class Normalizer:
    def __init__(self, config: dict):
        norm_cfg = config.get("norm_rules", {})
        l1 = norm_cfg.get("level_1", {})
        l2 = norm_cfg.get("level_2", {})
        self.unicode_form = l1.get("unicode_form", "NFKC")
        self.strip_ws = l1.get("strip_whitespace", True)
        self.remove_ctrl = l1.get("remove_control_chars", True)
        self.collapse_spaces = l1.get("collapse_internal_spaces", True)
        self.casefold = l2.get("casefold", True)

    def normalize_l1(self, token: str) -> str:
        """Level 1: Unicode normalize, strip whitespace, remove control chars."""
        t = unicodedata.normalize(self.unicode_form, token)
        if self.remove_ctrl:
            t = CONTROL_RE.sub("", t)
        if self.strip_ws:
            t = t.strip()
        if self.collapse_spaces:
            t = re.sub(r"\s+", " ", t)
        return t

    def canonical_key(self, token_l1: str) -> str:
        """Level 2: Casefold for canonical dedupe key."""
        if self.casefold:
            return token_l1.casefold()
        return token_l1

    def token_hash(self, canonical: str) -> str:
        """Stable hash of canonical key."""
        return hashlib.blake2b(canonical.encode("utf-8"), digest_size=16).hexdigest()

    def process(self, raw_token: str) -> Tuple[str, str, str]:
        """Returns (normalized_raw, canonical, hash)."""
        l1 = self.normalize_l1(raw_token)
        canonical = self.canonical_key(l1)
        h = self.token_hash(canonical)
        return l1, canonical, h
