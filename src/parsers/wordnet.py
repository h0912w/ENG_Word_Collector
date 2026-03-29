"""WordNet index file parser."""
from __future__ import annotations
import gzip
import logging
import tarfile
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


class WordNetParser:
    """Parser for WordNet index files."""

    def __init__(self, source_type: str = "wordnet_index"):
        self.source_type = source_type

    def parse(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        suffix = "".join(file_path.suffixes).lower()
        if ".tar" in suffix:
            yield from self._parse_tar(file_path, max_tokens)
        elif ".gz" in suffix:
            yield from self._parse_gz(file_path, max_tokens)
        else:
            yield from self._parse_plain(file_path, max_tokens)

    def _parse_tar(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        count = 0
        with tarfile.open(file_path, "r:gz") as tar:
            for member in tar.getmembers():
                name = member.name
                # WordNet index files: index.noun, index.verb, index.adj, index.adv, data.*
                basename = name.split("/")[-1]
                if not (basename.startswith("index.") or basename.startswith("data.")):
                    continue
                if member.isfile():
                    f = tar.extractfile(member)
                    if f is None:
                        continue
                    content = f.read().decode("utf-8", errors="replace")
                    for word in _parse_wordnet_index(content, max_tokens - count if max_tokens else None):
                        yield word
                        count += 1
                        if max_tokens and count >= max_tokens:
                            break
                if max_tokens and count >= max_tokens:
                    break
        logger.info(f"[WORDNET] Yielded ~{count} tokens")

    def _parse_gz(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        with gzip.open(file_path, "rt", encoding="utf-8", errors="replace") as f:
            content = f.read()
        yield from _parse_wordnet_index(content, max_tokens)

    def _parse_plain(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        yield from _parse_wordnet_index(content, max_tokens)


def _parse_wordnet_index(content: str, max_tokens: int = None) -> Iterator[str]:
    """Parse WordNet index format: lemma pos synset_cnt ..."""
    count = 0
    for line in content.splitlines():
        if max_tokens and count >= max_tokens:
            break
        if line.startswith(" ") or not line.strip():
            continue
        parts = line.split()
        if not parts:
            continue
        lemma = parts[0]
        # Convert underscores to spaces or hyphens for multi-word
        # Also yield the underscore form
        if 2 <= len(lemma) <= 100:
            yield lemma
            count += 1
            if max_tokens and count >= max_tokens:
                break
            if "_" in lemma:
                yield lemma.replace("_", " ")
                count += 1
                if max_tokens and count >= max_tokens:
                    break
                yield lemma.replace("_", "-")
                count += 1
                if max_tokens and count >= max_tokens:
                    break
