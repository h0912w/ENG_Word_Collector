"""Wiktionary XML dump parser - streaming."""
from __future__ import annotations
import bz2
import gzip
import logging
import re
from pathlib import Path
from typing import Iterator
from lxml import etree

logger = logging.getLogger(__name__)

NS = "http://www.mediawiki.org/xml/dtd/mediawiki"
TITLE_TAG = f"{{{NS}}}title"
TEXT_TAG = f"{{{NS}}}text"
PAGE_TAG = f"{{{NS}}}page"

# Only English entries (== English == section header)
EN_SECTION_RE = re.compile(r"==\s*English\s*==")
WORD_RE = re.compile(r"[\w''\-]+", re.UNICODE)


class WiktionaryParser:
    """Streaming parser for Wiktionary XML bz2 dumps."""

    def __init__(self, source_type: str = "wiktionary_xml"):
        self.source_type = source_type

    def parse(self, file_path: Path, max_tokens: int = None) -> Iterator[str]:
        """Yield raw token strings from Wiktionary dump."""
        open_fn = _get_open_fn(file_path)
        count = 0
        try:
            with open_fn(file_path, "rb") as raw:
                context = etree.iterparse(raw, events=("end",), tag=PAGE_TAG, recover=True)
                for _event, page_elem in context:
                    if max_tokens and count >= max_tokens:
                        break
                    title, text = _extract_page(page_elem)
                    page_elem.clear(keep_tail=True)
                    if not title or not text:
                        continue
                    # Yield the title itself
                    yield title.strip()
                    count += 1
                    if max_tokens and count >= max_tokens:
                        break
                    # If English section exists, yield words from it
                    if EN_SECTION_RE.search(text):
                        for word in _extract_words_from_text(text, max_tokens - count if max_tokens else None):
                            yield word
                            count += 1
                            if max_tokens and count >= max_tokens:
                                break
        except Exception as e:
            logger.error(f"[WIKTIONARY] Parse error: {e}")
        logger.info(f"[WIKTIONARY] Yielded ~{count} tokens from text")


def _get_open_fn(path: Path):
    suffix = "".join(path.suffixes).lower()
    if ".bz2" in suffix:
        return bz2.open
    if ".gz" in suffix:
        return gzip.open
    return open


def _extract_page(elem):
    title = None
    text = None
    for child in elem:
        tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
        if tag == "title":
            title = child.text or ""
        elif tag == "revision":
            for sub in child:
                stag = sub.tag.split("}")[-1] if "}" in sub.tag else sub.tag
                if stag == "text":
                    text = sub.text or ""
    return title, text


def _extract_words_from_text(text: str, max_tokens: int = None) -> Iterator[str]:
    count = 0
    # Extract headwords and form lines
    for line in text.splitlines():
        if max_tokens and count >= max_tokens:
            break
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("[[File"):
            continue
        # Extract word-like tokens from line
        for m in WORD_RE.finditer(line):
            if max_tokens and count >= max_tokens:
                break
            w = m.group()
            if 2 <= len(w) <= 100:
                yield w
                count += 1
