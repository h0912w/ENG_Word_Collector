"""Kaikki JSONL parser - streaming."""
from __future__ import annotations
import gzip
import json
import logging
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


class KaikkiParser:
    """Streaming parser for Kaikki JSONL.gz dumps."""

    def __init__(self, source_type: str = "kaikki_jsonl"):
        self.source_type = source_type

    def parse(self, file_path: Path) -> Iterator[str]:
        open_fn = gzip.open if str(file_path).endswith(".gz") else open
        count = 0
        try:
            with open_fn(file_path, "rt", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    # Word itself
                    word = entry.get("word", "")
                    if word:
                        yield word
                        count += 1
                    # Forms
                    for form_obj in entry.get("forms", []):
                        form = form_obj.get("form", "")
                        if form and form != word:
                            yield form
                            count += 1
                    # Senses - extract example words
                    for sense in entry.get("senses", []):
                        for ex in sense.get("examples", []):
                            text = ex.get("text", "")
                            if text:
                                for token in _basic_tokenize(text):
                                    yield token
                                    count += 1
        except Exception as e:
            logger.error(f"[KAIKKI] Parse error: {e}")
        logger.info(f"[KAIKKI] Yielded ~{count} tokens")


def _basic_tokenize(text: str):
    import re
    for m in re.finditer(r"[a-zA-Z][a-zA-Z0-9''\-]*[a-zA-Z0-9]|[a-zA-Z]", text):
        w = m.group()
        if 2 <= len(w) <= 100:
            yield w
