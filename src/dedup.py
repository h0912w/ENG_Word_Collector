"""Deduplication engine - Bloom filter + LMDB exact registry."""
from __future__ import annotations
import logging
import pickle
import struct
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import lmdb
    HAS_LMDB = True
except ImportError:
    HAS_LMDB = False
    logger.warning("[DEDUP] lmdb not installed; falling back to dict-based registry")

try:
    from pybloom_live import ScalableBloomFilter
    HAS_BLOOM = True
except ImportError:
    HAS_BLOOM = False
    logger.warning("[DEDUP] pybloom_live not installed; Bloom filter disabled")


class DedupEngine:
    """Two-stage deduplication: Bloom filter + exact LMDB registry."""

    def __init__(self, registry_path: Path, bloom_config: dict):
        self.registry_path = registry_path
        registry_path.mkdir(parents=True, exist_ok=True)

        # Bloom filter persistence path
        self._bloom_path = registry_path / "bloom_filter.pkl"

        # Bloom filter - try to load from disk
        capacity = bloom_config.get("capacity", 10_000_000)
        error_rate = bloom_config.get("error_rate", 0.001)
        if HAS_BLOOM:
            self._bloom = self._load_bloom_filter()
            if self._bloom is None:
                # Create new if load failed
                self._bloom = ScalableBloomFilter(
                    initial_capacity=min(capacity, 1_000_000),
                    error_rate=error_rate,
                    mode=ScalableBloomFilter.LARGE_SET_GROWTH,
                )
                logger.info("[DEDUP] Created new Bloom filter")
            else:
                logger.info("[DEDUP] Loaded Bloom filter from disk")
        else:
            self._bloom = None

        # LMDB exact registry
        if HAS_LMDB:
            map_size_gb = bloom_config.get("map_size_gb", 10)
            # Windows compatibility: use writemap=False, lock=True
            self._env = lmdb.open(
                str(registry_path / "exact_registry"),
                map_size=map_size_gb * 1024 ** 3,
                max_dbs=1,
                sync=False,
                writemap=False,  # Changed for Windows compatibility
                lock=True,
                max_readers=128,
                meminit=False,
            )
            self._db = self._env.open_db(b"tokens")
        else:
            self._env = None
            self._fallback_set: set = set()

        self._new_count = 0
        self._dup_count = 0

    def _load_bloom_filter(self):
        """Load Bloom filter from disk if exists."""
        if not self._bloom_path.exists():
            return None
        try:
            with open(self._bloom_path, "rb") as f:
                return pickle.load(f)
        except Exception as e:
            logger.warning(f"[DEDUP] Failed to load Bloom filter: {e}")
            return None

    def _save_bloom_filter(self):
        """Save Bloom filter to disk."""
        if self._bloom is None:
            return
        try:
            with open(self._bloom_path, "wb") as f:
                pickle.dump(self._bloom, f)
            logger.debug(f"[DEDUP] Saved Bloom filter to {self._bloom_path}")
        except Exception as e:
            logger.warning(f"[DEDUP] Failed to save Bloom filter: {e}")

    def is_new(self, token_hash: str) -> bool:
        """Return True if token is new (not seen before)."""
        key = token_hash.encode("utf-8")

        # Stage 1: Bloom filter fast check
        if self._bloom is not None:
            if key in self._bloom:
                # Might be a false positive - check exact registry
                if self._exact_exists(key):
                    self._dup_count += 1
                    return False
                # False positive - it's actually new
                return True
            # Bloom says not seen - definitely new
            return True
        else:
            # No bloom filter - go straight to exact registry
            return not self._exact_exists(key)

    def mark_seen(self, token_hash: str):
        """Mark token as seen in both bloom and exact registry."""
        key = token_hash.encode("utf-8")
        if self._bloom is not None:
            self._bloom.add(key)
        self._exact_insert(key)
        self._new_count += 1

    def is_new_and_mark(self, token_hash: str) -> bool:
        """Atomic check-and-mark within a single LMDB transaction.

        This operation is thread-safe ONLY when used from a single thread.
        Multi-threaded or multi-process usage requires external synchronization.

        Returns True if the token was new (first time seen).
        """
        key = token_hash.encode("utf-8")

        # Atomic check-and-mark within single LMDB transaction
        if self._env is not None:
            with self._env.begin(db=self._db, write=True) as txn:
                exists = txn.get(key) is not None
                if not exists:
                    txn.put(key, b"\x01")
                    # Also update bloom filter (outside transaction, idempotent)
                    if self._bloom is not None:
                        self._bloom.add(key)
                    self._new_count += 1
                    return True
                else:
                    self._dup_count += 1
                    return False
        else:
            # Fallback: use set-based registry with lock
            if key in self._fallback_set:
                self._dup_count += 1
                return False
            else:
                self._fallback_set.add(key)
                if self._bloom is not None:
                    self._bloom.add(key)
                self._new_count += 1
                return True

    def _exact_exists(self, key: bytes) -> bool:
        if self._env is not None:
            with self._env.begin(db=self._db) as txn:
                return txn.get(key) is not None
        return key in self._fallback_set

    def _exact_insert(self, key: bytes):
        if self._env is not None:
            with self._env.begin(db=self._db, write=True) as txn:
                txn.put(key, b"\x01")
        else:
            self._fallback_set.add(key)

    def batch_insert(self, hashes: list):
        """Batch insert into exact registry."""
        if self._env is not None:
            with self._env.begin(db=self._db, write=True) as txn:
                for h in hashes:
                    key = h.encode("utf-8") if isinstance(h, str) else h
                    txn.put(key, b"\x01")
            if self._bloom is not None:
                for h in hashes:
                    key = h.encode("utf-8") if isinstance(h, str) else h
                    self._bloom.add(key)
        else:
            for h in hashes:
                key = h.encode("utf-8") if isinstance(h, str) else h
                self._fallback_set.add(key)

    def close(self):
        # Save Bloom filter before closing
        self._save_bloom_filter()
        if self._env is not None:
            self._env.close()

    @property
    def stats(self) -> dict:
        return {"new": self._new_count, "duplicate": self._dup_count}
