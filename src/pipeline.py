"""Main pipeline orchestrator."""
from __future__ import annotations
import logging
import time
import uuid
from pathlib import Path
from typing import List, Optional

from .config_loader import RuntimeConfig
from .models import SourceEntry, SourceState, RunStats, TokenRecord
from .source_loader import SourceLoader
from .downloader import download_file, file_hash
from .parsers import get_parser
from .tokenizer import Tokenizer
from .normalizer import Normalizer
from .dedup import DedupEngine
from .storage import ShardedParquetStore, CatalogDB
from .reporter import Reporter
from .tier_classifier import classify_tier, build_source_tier_map

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, config: RuntimeConfig):
        self.config = config
        self.run_id = f"run_{int(time.time())}_{uuid.uuid4().hex[:8]}"

        # Ensure directories
        config.ensure_dirs()

        # Components
        self.source_loader = SourceLoader(config)
        self.tokenizer = Tokenizer({
            "min_length": config.tokenizer.get("min_length", 2),
            "max_length": config.tokenizer.get("max_length", 100),
            "tok_rules": config.tok_rules,
        })
        self.normalizer = Normalizer({
            "norm_rules": config.norm_rules,
        })
        self.dedup = DedupEngine(
            registry_path=config.resolve_path("registry"),
            bloom_config={
                **config.bloom,
                "map_size_gb": config.storage.get("registry_map_size_gb", 10),
            }
        )
        self.store = ShardedParquetStore(
            warehouse_path=config.resolve_path("warehouse"),
            storage_config=config.storage,
        )
        self.catalog = CatalogDB(config.resolve_path("catalog"))
        self.reporter = Reporter(
            reports_path=config.resolve_path("reports"),
            exports_path=config.resolve_path("exports"),
            samples_path=config.resolve_path("samples"),
        )

        self.source_tier_map = build_source_tier_map(config.norm_rules)
        self.run_stats = RunStats(run_id=self.run_id, started_at=time.time())
        self._new_tokens_buffer: List[str] = []
        self._source_stats: List[dict] = []
        self._batch_size = config.run.get("batch_size", 10000)
        self._failed_token_samples: List[dict] = []  # Track failed tokens for debugging
        self._max_failed_samples = 100  # Limit sample size

    def run(self, modes: Optional[List[str]] = None):
        logger.info(f"[PIPELINE] Starting run: {self.run_id}")

        # Step 1: Load sources
        sources = self.source_loader.load_sources()
        logger.info(f"[PIPELINE] Loaded {len(sources)} sources")

        # Step 2: Determine incremental targets
        targets = self.source_loader.determine_incremental_targets(sources)
        logger.info(f"[PIPELINE] Incremental targets: {len(targets)}")

        # Register all sources in catalog
        for src in sources:
            self.catalog.upsert_source({
                "source_id": src.id,
                "name": src.name,
                "tier": src.tier,
                "type": src.type,
                "url": src.url,
                "license": src.license,
                "enabled": src.enabled,
                "last_processed": src.last_processed,
            })

        # Process each target
        for src in targets:
            try:
                self._process_source(src)
                self.run_stats.sources_processed += 1
            except Exception as e:
                logger.error(f"[PIPELINE] Source {src.id} failed: {e}", exc_info=True)
                self.run_stats.errors += 1
                src.state = SourceState.FAILED_ESCALATED
                self.source_loader.mark_failed(src.id, str(e))

        # Flush remaining storage
        self.store.flush_all()

        # Finalize
        self.run_stats.finished_at = time.time()
        self._finalize()

    def _process_source(self, src: SourceEntry):
        logger.info(f"[PIPELINE] Processing: {src.id} ({src.type})")
        src.state = SourceState.DOWNLOADING

        # Step 3: Download
        raw_dir = self.config.resolve_path("raw")
        filename = src.url.split("/")[-1] or f"{src.id}.dat"
        local_path = raw_dir / src.id / filename
        local_path.parent.mkdir(parents=True, exist_ok=True)

        max_retries = self.config.run.get("max_retries", 3)
        retry_delay = self.config.run.get("retry_delay_sec", 5)
        expected_hash = getattr(src, "expected_hash", None)  # Get expected_hash if available

        local_path = download_file(
            url=src.url,
            dest_path=local_path,
            max_retries=max_retries,
            retry_delay=retry_delay,
            expected_hash=expected_hash,
        )
        src.local_path = str(local_path)
        src.checksum = file_hash(local_path)
        src.state = SourceState.DOWNLOADED
        logger.info(f"[PIPELINE] Downloaded: {local_path}")

        # Step 4-5: Parse and tokenize
        parser_cls = get_parser(src.type)
        if parser_cls is None:
            logger.warning(f"[PIPELINE] No parser for type {src.type}, skipping")
            src.state = SourceState.SKIPPED
            return

        src.state = SourceState.PARSING
        parser = parser_cls(source_type=src.type)

        # Step 6-9: Normalize, dedup, store
        src.state = SourceState.TOKENIZING
        batch: List[dict] = []
        extracted = 0
        new_count = 0
        dup_count = 0
        tier = self.source_tier_map.get(src.id, "tier_3_web_clean")

        # QA 테스트용: max_tokens 설정이 있으면 그만큼만 처리
        max_tokens = src.max_tokens if hasattr(src, 'max_tokens') and src.max_tokens else None

        for raw_token in parser.parse(local_path, max_tokens=max_tokens):
            extracted += 1
            self.run_stats.tokens_extracted += 1

            # QA 테스트용: max_tokens에 도달하면 중단 (parser에서도 처리하지만 이중 확인)
            if max_tokens and extracted > max_tokens:
                logger.info(f"[QA] Reached max_tokens={max_tokens} for {src.id}, stopping")
                break

            # Normalize with error logging
            try:
                l1, canonical, h = self.normalizer.process(raw_token)
            except Exception as e:
                self.run_stats.tokens_filtered += 1
                if len(self._failed_token_samples) < self._max_failed_samples:
                    self._failed_token_samples.append({
                        "raw_token": raw_token[:100],  # Truncate for logging
                        "error": str(e),
                        "stage": "normalization"
                    })
                logger.debug(f"[NORMALIZE] Failed for token: {raw_token[:50]}... Error: {e}")
                continue

            if not canonical or len(canonical) < 2:
                self.run_stats.tokens_filtered += 1
                if len(self._failed_token_samples) < self._max_failed_samples:
                    self._failed_token_samples.append({
                        "raw_token": raw_token[:100],
                        "canonical": canonical,
                        "error": "too_short_or_empty",
                        "stage": "filter"
                    })
                continue

            src.state = SourceState.DEDUP_CHECKING
            if self.dedup.is_new_and_mark(h):
                new_count += 1
                self.run_stats.tokens_new += 1
                token_tier = classify_tier(canonical, src.id, self.source_tier_map)
                rec = {
                    "token_raw": l1,
                    "token_canonical": canonical,
                    "token_hash": h,
                    "source_id": src.id,
                    "source_type": src.type,
                    "first_seen_at": time.time(),
                    "run_id": self.run_id,
                    "token_len": len(l1),
                    "char_class": _classify(l1),
                    "quality_flags": "",
                    "tier": token_tier,
                }
                batch.append(rec)
                self._new_tokens_buffer.append(canonical)
                if len(batch) >= self._batch_size:
                    src.state = SourceState.COMMITTING
                    self.store.flush_batch(batch)
                    batch = []
            else:
                dup_count += 1
                self.run_stats.tokens_duplicate += 1

        # Flush remaining batch
        if batch:
            src.state = SourceState.COMMITTING
            self.store.flush_batch(batch)

        src.state = SourceState.DONE
        self.source_loader.mark_done(src.id, {
            "tokens_extracted": extracted,
            "tokens_new": new_count,
            "checksum": src.checksum,
        })

        self._source_stats.append({
            "source_id": src.id,
            "extracted": extracted,
            "new": new_count,
            "duplicate": dup_count,
        })
        self.catalog.upsert_run_stats(self.run_id, src.id, extracted, new_count, dup_count)
        logger.info(f"[PIPELINE] {src.id}: extracted={extracted:,} new={new_count:,} dup={dup_count:,}")

    def _finalize(self):
        stats = {
            "run_id": self.run_id,
            "started_at": self.run_stats.started_at,
            "finished_at": self.run_stats.finished_at,
            "sources_processed": self.run_stats.sources_processed,
            "tokens_extracted": self.run_stats.tokens_extracted,
            "tokens_new": self.run_stats.tokens_new,
            "tokens_duplicate": self.run_stats.tokens_duplicate,
            "tokens_filtered": self.run_stats.tokens_filtered,
            "errors": self.run_stats.errors,
        }
        self.catalog.upsert_run(stats)
        sample = self._new_tokens_buffer[:1000]
        self.reporter.write_run_report(self.run_id, stats, self._source_stats, sample, self._failed_token_samples)
        self.reporter.write_new_tokens_export(self.run_id, self._new_tokens_buffer)
        self.reporter.write_sample(self.run_id, sample)
        if self._failed_token_samples:
            self.reporter.write_failed_samples(self.run_id, self._failed_token_samples)

        # Create the all_words_deduped.txt.zst export (original design requirement)
        all_words = self.store.get_all_canonical_words()
        self.reporter.write_all_words_deduped(all_words)

        self.dedup.close()
        self.catalog.close()
        logger.info(f"[PIPELINE] Run complete: {self.run_id}")
        logger.info(f"[PIPELINE] New tokens: {self.run_stats.tokens_new:,}")
        logger.info(f"[PIPELINE] Total unique words: {len(all_words):,}")
        if self._failed_token_samples:
            logger.info(f"[PIPELINE] Failed/filtered tokens: {len(self._failed_token_samples)} samples logged")


def _classify(token: str) -> str:
    has_alpha = any(c.isalpha() for c in token)
    has_digit = any(c.isdigit() for c in token)
    has_hyphen = "-" in token
    has_apos = "'" in token
    if has_alpha and has_digit:
        return "alphanumeric"
    if has_hyphen:
        return "hyphenated"
    if has_apos:
        return "apostrophe"
    if token.isupper() and len(token) > 1:
        return "uppercase"
    if token and token[0].isupper():
        return "titlecase"
    return "alpha"
