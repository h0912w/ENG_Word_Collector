"""Configuration loader with schema validation."""
from __future__ import annotations
import os
import yaml
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass

# Try to import pydantic for schema validation
try:
    from pydantic import BaseModel, Field, validator
    HAS_PYDANTIC = True
except ImportError:
    HAS_PYDANTIC = False
    # Use simple dataclasses as fallback
    def validator(*args, **kwargs):
        def decorator(func):
            return func
        return decorator


def load_yaml(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass
class SourceConfigSchema:
    """Schema validation for source entries."""
    id: str
    name: str
    type: str
    url: str
    format: str
    tier: int = 99
    license: str = "unknown"
    priority: int = 99
    incremental_key: str = "file_hash"
    enabled: bool = True
    notes: str = ""
    expected_hash: Optional[str] = None
    max_tokens: Optional[int] = None  # QA testing: max tokens to process


if HAS_PYDANTIC:
    class SourceConfigModel(BaseModel):
        """Pydantic model for source config validation."""
        id: str
        name: str
        type: str
        url: str
        format: str
        tier: int = 99
        license: str = "unknown"
        priority: int = 99
        incremental_key: str = "file_hash"
        enabled: bool = True
        notes: str = ""
        expected_hash: Optional[str] = None
        max_tokens: Optional[int] = None  # QA testing: max tokens to process

        @validator("url")
        def validate_url(cls, v):
            if not v or not isinstance(v, str):
                raise ValueError("URL must be a non-empty string")
            # Support both remote URLs and local file paths
            if not v.startswith(("http://", "https://", "ftp://", "data/", "./", "../", "/")):
                raise ValueError(f"URL must be a valid remote URL or local file path: {v}")
            return v

        @validator("id")
        def validate_id(cls, v):
            if not v or not isinstance(v, str):
                raise ValueError("Source ID must be a non-empty string")
            if not v.replace("_", "").replace("-", "").isalnum():
                raise ValueError(f"Source ID must be alphanumeric with underscores/hyphens: {v}")
            return v

        @validator("type")
        def validate_type(cls, v):
            valid_types = {
                "wiktionary_xml", "kaikki_jsonl", "wordlist_txt",
                "wordnet_index", "wikipedia_titles", "common_crawl_wet",
                "wiktionary_titles"
            }
            if v not in valid_types:
                # Log warning but don't fail - allow custom types
                import logging
                logger = logging.getLogger(__name__)
                logger.warning(f"Unknown source type: {v}")
            return v

    class SourceRegistryModel(BaseModel):
        """Pydantic model for source registry."""
        sources: List[SourceConfigModel]

else:
    SourceConfigModel = None
    SourceRegistryModel = None


class RuntimeConfig:
    def __init__(self, config_dir: str = "config"):
        self.config_dir = Path(config_dir)
        self._runtime = load_yaml(self.config_dir / "runtime.yaml")
        self._sources_raw = self._load_source_registry()
        self._tok_rules = load_yaml(self.config_dir / "tokenization_rules.yaml")
        self._norm_rules = load_yaml(self.config_dir / "normalization_rules.yaml")

    def _load_source_registry(self) -> Dict[str, Any]:
        """Load and validate source registry."""
        raw = load_yaml(self.config_dir / "source_registry.yaml")
        if HAS_PYDANTIC and SourceRegistryModel is not None:
            try:
                validated = SourceRegistryModel(**raw)
                return validated.dict()
            except Exception as e:
                raise ValueError(f"Source registry validation failed: {e}")
        return raw

    @property
    def run(self) -> dict:
        return self._runtime.get("run", {})

    @property
    def paths(self) -> dict:
        return self._runtime.get("paths", {})

    @property
    def storage(self) -> dict:
        return self._runtime.get("storage", {})

    @property
    def bloom(self) -> dict:
        return self._runtime.get("bloom_filter", {})

    @property
    def tokenizer(self) -> dict:
        return self._runtime.get("tokenizer", {})

    @property
    def quality(self) -> dict:
        return self._runtime.get("quality", {})

    @property
    def sources_raw(self) -> list:
        return self._sources_raw.get("sources", [])

    @property
    def tok_rules(self) -> dict:
        return self._tok_rules

    @property
    def norm_rules(self) -> dict:
        return self._norm_rules

    def resolve_path(self, key: str) -> Path:
        p = self.paths.get(key, key)
        return Path(p)

    def ensure_dirs(self):
        for key in ["raw", "stage", "warehouse", "registry", "catalog",
                    "reports", "exports", "samples"]:
            self.resolve_path(key).mkdir(parents=True, exist_ok=True)
        # harvest history dir
        Path(self.paths.get("harvest_history", "data/harvest_history.json")).parent.mkdir(parents=True, exist_ok=True)
