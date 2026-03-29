"""Common Crawl WET file parser."""
from __future__ import annotations
import gzip
import io
import logging
import re
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)

try:
    from warcio.archiveiterator import ArchiveIterator
    HAS_WARCIO = True
except ImportError:
    HAS_WARCIO = False
    logger.warning("[CC] warcio not installed; WET parsing disabled")

WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9''\-]*[a-zA-Z0-9]|[a-zA-Z]")


class CommonCrawlWETParser:
    """Streaming parser for Common Crawl WET files."""

    def __init__(self, source_type: str = "common_crawl_wet"):
        self.source_type = source_type

    def parse(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        if not HAS_WARCIO:
            logger.error("[CC] warcio not available")
            return
        suffix = "".join(file_path.suffixes).lower()
        if file_path.suffix == ".gz":
            yield from self._parse_wet_gz(file_path, max_tokens)
        elif file_path.suffix == ".paths":
            # paths file - skip, handled at pipeline level
            return
        else:
            yield from self._parse_wet_gz(file_path, max_tokens)

    def _parse_wet_gz(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        count = 0
        try:
            with open(file_path, "rb") as f:
                for record in ArchiveIterator(f):
                    if max_tokens and count >= max_tokens:
                        break
                    if record.rec_type != "conversion":
                        continue
                    content = record.content_stream().read()
                    try:
                        text = content.decode("utf-8", errors="replace")
                    except Exception:
                        continue
                    for m in WORD_RE.finditer(text):
                        if max_tokens and count >= max_tokens:
                            break
                        w = m.group()
                        if 2 <= len(w) <= 100:
                            yield w
                            count += 1
        except Exception as e:
            logger.error(f"[CC] Parse error {file_path}: {e}")
        logger.info(f"[CC] Yielded ~{count} tokens from {file_path.name}")
