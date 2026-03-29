"""Tokenizer - extract token candidates from text streams."""
from __future__ import annotations
import re
import unicodedata
from typing import Iterator, List


class Tokenizer:
    def __init__(self, config: dict):
        self.min_len = config.get("min_length", 2)
        self.max_len = config.get("max_length", 100)
        tok_cfg = config.get("tok_rules", {})
        self._patterns = self._compile_patterns(tok_cfg)

    def _compile_patterns(self, cfg: dict) -> List[re.Pattern]:
        patterns = []
        for p in cfg.get("patterns", []):
            if p.get("enabled", True):
                try:
                    patterns.append(re.compile(p["regex"]))
                except re.error:
                    pass
        if not patterns:
            # Default pattern
            patterns = [re.compile(r"[a-zA-Z][a-zA-Z0-9''\-]*[a-zA-Z0-9]|[a-zA-Z]")]
        return patterns

    def tokenize(self, text: str) -> Iterator[str]:
        """Extract candidate tokens from text."""
        if not text:
            return
        for pat in self._patterns:
            for m in pat.finditer(text):
                w = m.group()
                if self.min_len <= len(w) <= self.max_len:
                    yield w

    def tokenize_stream(self, texts: Iterator[str]) -> Iterator[str]:
        for text in texts:
            yield from self.tokenize(text)
