"""Data models for the ENG Word Collector."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
import time


class SourceState(Enum):
    PENDING_SOURCE = "PENDING_SOURCE"
    DOWNLOADING = "DOWNLOADING"
    DOWNLOADED = "DOWNLOADED"
    PARSING = "PARSING"
    TOKENIZING = "TOKENIZING"
    DEDUP_CHECKING = "DEDUP_CHECKING"
    COMMITTING = "COMMITTING"
    DONE = "DONE"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_ESCALATED = "FAILED_ESCALATED"
    SKIPPED = "SKIPPED"
    REVIEW_CONFLICT = "REVIEW_CONFLICT"


class Tier(str, Enum):
    TIER_1_LEXICON = "tier_1_lexicon"
    TIER_2_ENTITY = "tier_2_entity"
    TIER_3_WEB_CLEAN = "tier_3_web_clean"
    TIER_4_WEB_LONGTAIL = "tier_4_web_longtail"
    TIER_5_NOISY = "tier_5_noisy"


@dataclass
class SourceEntry:
    id: str
    name: str
    tier: int
    type: str
    url: str
    format: str
    license: str
    priority: int
    incremental_key: str
    enabled: bool
    notes: str = ""
    state: SourceState = SourceState.PENDING_SOURCE
    local_path: Optional[str] = None
    checksum: Optional[str] = None
    expected_hash: Optional[str] = None  # Expected SHA256 hash for integrity verification
    max_tokens: Optional[int] = None  # Max tokens to process (for QA testing)
    last_processed: Optional[str] = None


@dataclass
class TokenRecord:
    token_raw: str
    token_canonical: str
    token_hash: str
    source_id: str
    source_type: str
    first_seen_at: float
    run_id: str
    token_len: int
    char_class: str
    quality_flags: str
    tier: str

    @classmethod
    def create(cls, raw: str, canonical: str, source_id: str, source_type: str, run_id: str, tier: str) -> "TokenRecord":
        h = hashlib.blake2b(canonical.encode("utf-8"), digest_size=16).hexdigest()
        char_class = _classify(raw)
        return cls(
            token_raw=raw,
            token_canonical=canonical,
            token_hash=h,
            source_id=source_id,
            source_type=source_type,
            first_seen_at=time.time(),
            run_id=run_id,
            token_len=len(raw),
            char_class=char_class,
            quality_flags="",
            tier=tier,
        )


def _classify(token: str) -> str:
    has_alpha = any(c.isalpha() for c in token)
    has_digit = any(c.isdigit() for c in token)
    has_hyphen = "-" in token
    has_apos = "'" in token
    if has_alpha and has_digit:
        return "alphanumeric"
    if has_hyphen:
        return "hyphenated"
    if has_apos:
        return "apostrophe"
    if token.isupper():
        return "uppercase"
    if token[0].isupper() if token else False:
        return "titlecase"
    return "alpha"


@dataclass
class RunStats:
    run_id: str
    started_at: float
    sources_processed: int = 0
    tokens_extracted: int = 0
    tokens_new: int = 0
    tokens_duplicate: int = 0
    tokens_filtered: int = 0
    errors: int = 0
    finished_at: Optional[float] = None
