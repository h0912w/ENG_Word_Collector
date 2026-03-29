"""Generic wordlist parser (one word per line)."""
from __future__ import annotations
import gzip
import logging
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


class WordlistParser:
    """Parser for plain wordlist files, one token per line."""

    def __init__(self, source_type: str = "wordlist_plain"):
        self.source_type = source_type

    def parse(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        open_fn = gzip.open if str(file_path).endswith(".gz") else open
        count = 0
        with open_fn(file_path, "rt", encoding="utf-8", errors="replace") as f:
            for line in f:
                w = line.strip()
                if w and 2 <= len(w) <= 100 and not w.startswith("#"):
                    yield w
                    count += 1
                    if max_tokens and count >= max_tokens:
                        break
        logger.info(f"[WORDLIST] Yielded ~{count} tokens")
