"""Wikipedia titles dump parser."""
from __future__ import annotations
import gzip
import logging
import re
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)

# Filter out clearly non-English titles (basic heuristic)
MOSTLY_ASCII = re.compile(r"^[\x00-\x7F\s\-_'.,()/]+$")
WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9''\-]*[a-zA-Z0-9]|[a-zA-Z]")


class WikipediaTitlesParser:
    """Parser for Wikipedia all-titles dump (one title per line)."""

    def __init__(self, source_type: str = "wikipedia_titles"):
        self.source_type = source_type

    def parse(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        open_fn = gzip.open if str(file_path).endswith(".gz") else open
        count = 0
        try:
            with open_fn(file_path, "rt", encoding="utf-8", errors="replace") as f:
                for line in f:
                    title = line.strip()
                    if not title:
                        continue
                    # Yield full title
                    if 2 <= len(title) <= 200:
                        yield title
                        count += 1
                        if max_tokens and count >= max_tokens:
                            break
                    # Also extract individual tokens from title (only if not at limit)
                    if not (max_tokens and count >= max_tokens):
                        for m in WORD_RE.finditer(title):
                            w = m.group()
                            if 2 <= len(w) <= 100:
                                yield w
                                count += 1
                                if max_tokens and count >= max_tokens:
                                    break
        except Exception as e:
            logger.error(f"[WIKIPEDIA] Parse error: {e}")
        logger.info(f"[WIKIPEDIA] Yielded ~{count} tokens")
