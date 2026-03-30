"""SCOWL / generic wordlist parser."""
from __future__ import annotations
import gzip
import io
import logging
import os
import tarfile
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


class ScowlParser:
    """Parser for SCOWL tar.gz wordlist archives or plain wordlist files."""

    def __init__(self, source_type: str = "wordlist_txt"):
        self.source_type = source_type

    def parse(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        suffix = "".join(file_path.suffixes).lower()
        if ".tar" in suffix:
            yield from self._parse_tar(file_path, max_tokens)
        elif suffix in (".gz",):
            yield from self._parse_gz(file_path, max_tokens)
        else:
            yield from self._parse_plain(file_path, max_tokens)

    def _parse_tar(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        count = 0
        try:
            with tarfile.open(file_path, "r:gz") as tar:
                for member in tar.getmembers():
                    if max_tokens and count >= max_tokens:
                        break
                    # SCOWL word files have no extension or .txt
                    name = member.name
                    basename = os.path.basename(name)
                    # Skip non-word files
                    if "." in basename and not basename.endswith(".txt"):
                        continue
                    if member.isfile():
                        f = tar.extractfile(member)
                        if f is None:
                            continue
                        try:
                            content = f.read().decode("utf-8", errors="replace")
                            for line in content.splitlines():
                                if max_tokens and count >= max_tokens:
                                    break
                                w = line.strip()
                                if w and 2 <= len(w) <= 100:
                                    yield w
                                    count += 1
                        except Exception as e:
                            logger.debug(f"[SCOWL] skip {name}: {e}")
        except Exception as e:
            logger.error(f"[SCOWL] tar parse error: {e}")
        logger.info(f"[SCOWL] Yielded ~{count} tokens")

    def _parse_gz(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        count = 0
        with gzip.open(file_path, "rt", encoding="utf-8", errors="replace") as f:
            for line in f:
                if max_tokens and count >= max_tokens:
                    break
                w = line.strip()
                if w and 2 <= len(w) <= 100:
                    yield w
                    count += 1
        logger.info(f"[SCOWL] Yielded ~{count} tokens from gz")

    def _parse_plain(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        count = 0
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if max_tokens and count >= max_tokens:
                    break
                w = line.strip()
                if w and 2 <= len(w) <= 100:
                    yield w
                    count += 1
        logger.info(f"[SCOWL] Yielded ~{count} tokens from plain")
