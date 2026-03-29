"""Source loader - loads source registry and determines incremental targets."""
from __future__ import annotations
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime

from .models import SourceEntry, SourceState
from .config_loader import RuntimeConfig

logger = logging.getLogger(__name__)


class SourceLoader:
    def __init__(self, config: RuntimeConfig):
        self.config = config
        self._history: Dict[str, dict] = self._load_history()

    def _load_history(self) -> Dict[str, dict]:
        history_path = self.config.resolve_path("harvest_history")
        if history_path.exists():
            with open(history_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def save_history(self):
        history_path = self.config.resolve_path("harvest_history")
        history_path.parent.mkdir(parents=True, exist_ok=True)
        with open(history_path, "w", encoding="utf-8") as f:
            json.dump(self._history, f, indent=2, ensure_ascii=False)

    def load_sources(self) -> List[SourceEntry]:
        sources = []
        for raw in self.config.sources_raw:
            entry = SourceEntry(
                id=raw["id"],
                name=raw["name"],
                tier=raw.get("tier", 99),
                type=raw["type"],
                url=raw["url"],
                format=raw["format"],
                license=raw.get("license", "unknown"),
                priority=raw.get("priority", 99),
                incremental_key=raw.get("incremental_key", "file_hash"),
                enabled=raw.get("enabled", True),
                notes=raw.get("notes", ""),
                expected_hash=raw.get("expected_hash"),  # Load expected_hash if present
                max_tokens=raw.get("max_tokens"),  # Load max_tokens for QA testing
            )
            sources.append(entry)
        return sorted(sources, key=lambda s: s.priority)

    def determine_incremental_targets(self, sources: List[SourceEntry]) -> List[SourceEntry]:
        """Return only sources that need processing (new or updated)."""
        targets = []
        for src in sources:
            if not src.enabled:
                src.state = SourceState.SKIPPED
                logger.info(f"[SKIP] {src.id} - disabled")
                continue
            hist = self._history.get(src.id)
            if hist is None:
                logger.info(f"[NEW] {src.id} - first time")
                targets.append(src)
            else:
                last_done = hist.get("last_done_at")
                if last_done is None:
                    logger.info(f"[RETRY] {src.id} - never completed")
                    targets.append(src)
                else:
                    logger.info(f"[SKIP] {src.id} - already processed at {last_done}")
                    src.state = SourceState.SKIPPED
        return targets

    def mark_done(self, source_id: str, extra: Optional[dict] = None):
        self._history[source_id] = {
            "last_done_at": datetime.utcnow().isoformat(),
            **(extra or {}),
        }
        self.save_history()

    def mark_failed(self, source_id: str, reason: str):
        prev = self._history.get(source_id, {})
        prev["last_failed_at"] = datetime.utcnow().isoformat()
        prev["last_failure_reason"] = reason
        self._history[source_id] = prev
        self.save_history()
