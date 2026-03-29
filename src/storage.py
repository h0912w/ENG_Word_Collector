"""Storage engine - Parquet shards + DuckDB catalog."""
from __future__ import annotations
import json
import logging
import time
from pathlib import Path
from typing import Dict, List, Optional
import hashlib

logger = logging.getLogger(__name__)

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
    HAS_ARROW = True
except ImportError:
    HAS_ARROW = False
    logger.warning("[STORAGE] pyarrow not installed; Parquet storage disabled")

try:
    import duckdb
    HAS_DUCKDB = True
except ImportError:
    HAS_DUCKDB = False
    logger.warning("[STORAGE] duckdb not installed; catalog disabled")


SCHEMA = pa.schema([
    pa.field("token_raw", pa.string()),
    pa.field("token_canonical", pa.string()),
    pa.field("token_hash", pa.string()),
    pa.field("source_id", pa.string()),
    pa.field("source_type", pa.string()),
    pa.field("first_seen_at", pa.float64()),
    pa.field("run_id", pa.string()),
    pa.field("token_len", pa.int32()),
    pa.field("char_class", pa.string()),
    pa.field("quality_flags", pa.string()),
    pa.field("tier", pa.string()),
]) if HAS_ARROW else None


class ShardedParquetStore:
    """Append-only Parquet shard store partitioned by canonical key prefix."""

    def __init__(self, warehouse_path: Path, storage_config: dict):
        self.warehouse_path = warehouse_path
        self.warehouse_path.mkdir(parents=True, exist_ok=True)
        self.prefix_len = storage_config.get("shard_prefix_len", 2)
        self.max_rows = storage_config.get("shard_max_rows", 500_000)
        self.compression = storage_config.get("parquet_compression", "zstd")
        self._buffers: Dict[str, List[dict]] = {}
        self._shard_counts: Dict[str, int] = {}

    def _shard_key(self, canonical: str) -> str:
        key = canonical[:self.prefix_len] if len(canonical) >= self.prefix_len else canonical.ljust(self.prefix_len, "_")
        # Sanitize for filesystem
        return "".join(c if c.isalnum() else "_" for c in key)

    def append(self, record: dict):
        shard = self._shard_key(record["token_canonical"])
        if shard not in self._buffers:
            self._buffers[shard] = []
        self._buffers[shard].append(record)

    def flush_all(self):
        for shard in list(self._buffers.keys()):
            self.flush_shard(shard)

    def flush_shard(self, shard: str):
        """Flush shard buffer to a new Parquet file.

        Memory-safe implementation: Always creates new files, never loads
        existing files into memory. This follows the project's principle
        of avoiding full in-memory operations.
        """
        if not self._buffers.get(shard):
            return
        if not HAS_ARROW:
            logger.warning("[STORAGE] Cannot write Parquet - pyarrow not installed")
            self._buffers[shard] = []
            return

        records = self._buffers[shard]
        if not records:
            self._buffers[shard] = []
            return

        self._buffers[shard] = []
        shard_dir = self.warehouse_path / shard
        shard_dir.mkdir(parents=True, exist_ok=True)

        # Find existing shard files to determine next index
        existing = sorted(shard_dir.glob("part_*.parquet"))
        idx = len(existing)

        # Create new shard file (never append in-memory)
        new_file = shard_dir / f"part_{idx:05d}.parquet"

        # Build rows dict for schema-compliant table
        rows = {col: [] for col in SCHEMA.names}
        for rec in records:
            for col in SCHEMA.names:
                rows[col].append(rec.get(col))

        table = pa.table(rows, schema=SCHEMA)
        pq.write_table(table, new_file, compression=self.compression)
        logger.debug(f"[STORAGE] Wrote {len(records)} rows to {new_file}")

    def flush_batch(self, batch: List[dict]):
        for rec in batch:
            self.append(rec)
        self.flush_all()

    def get_all_canonical_words(self) -> List[str]:
        """Get all unique canonical words from all Parquet shards.

        Returns:
            Sorted list of unique canonical tokens.
        """
        if not HAS_ARROW:
            logger.warning("[STORAGE] Cannot read Parquet - pyarrow not installed")
            return []

        all_words = set()
        for shard_file in self.warehouse_path.rglob("*.parquet"):
            try:
                table = pq.read_table(shard_file)
                if "token_canonical" in table.column_names:
                    words = table.column("token_canonical").to_pylist()
                    all_words.update(words)
            except Exception as e:
                logger.warning(f"[STORAGE] Failed to read {shard_file}: {e}")

        return sorted(all_words)


class CatalogDB:
    """DuckDB-based metadata catalog."""

    def __init__(self, catalog_path: Path):
        self.catalog_path = catalog_path
        catalog_path.mkdir(parents=True, exist_ok=True)
        self.db_path = catalog_path / "catalog.duckdb"
        if HAS_DUCKDB:
            self._conn = duckdb.connect(str(self.db_path))
            self._init_schema()
        else:
            self._conn = None
            logger.warning("[CATALOG] duckdb not installed; catalog disabled")

    def _init_schema(self):
        if self._conn is None:
            return
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                run_id VARCHAR PRIMARY KEY,
                started_at DOUBLE,
                finished_at DOUBLE,
                sources_processed INTEGER,
                tokens_extracted INTEGER,
                tokens_new INTEGER,
                tokens_duplicate INTEGER,
                tokens_filtered INTEGER,
                errors INTEGER
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS sources (
                source_id VARCHAR PRIMARY KEY,
                name VARCHAR,
                tier INTEGER,
                type VARCHAR,
                url VARCHAR,
                license VARCHAR,
                enabled BOOLEAN,
                last_processed VARCHAR
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS source_files (
                id VARCHAR PRIMARY KEY,
                source_id VARCHAR,
                run_id VARCHAR,
                file_path VARCHAR,
                file_size BIGINT,
                file_hash VARCHAR,
                downloaded_at DOUBLE,
                parsed_at DOUBLE,
                tokens_extracted INTEGER,
                state VARCHAR
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS run_stats (
                run_id VARCHAR,
                source_id VARCHAR,
                tokens_extracted INTEGER,
                tokens_new INTEGER,
                tokens_duplicate INTEGER,
                recorded_at DOUBLE,
                PRIMARY KEY (run_id, source_id)
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS shard_manifest (
                shard_key VARCHAR,
                file_path VARCHAR,
                row_count INTEGER,
                updated_at DOUBLE,
                PRIMARY KEY (shard_key, file_path)
            )
        """)

    def upsert_run(self, stats: dict):
        if self._conn is None:
            return
        self._conn.execute("""
            INSERT OR REPLACE INTO runs VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, [
            stats.get("run_id"), stats.get("started_at"), stats.get("finished_at"),
            stats.get("sources_processed", 0), stats.get("tokens_extracted", 0),
            stats.get("tokens_new", 0), stats.get("tokens_duplicate", 0),
            stats.get("tokens_filtered", 0), stats.get("errors", 0),
        ])

    def upsert_source(self, source: dict):
        if self._conn is None:
            return
        self._conn.execute("""
            INSERT OR REPLACE INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            source.get("source_id"), source.get("name"), source.get("tier"),
            source.get("type"), source.get("url"), source.get("license"),
            source.get("enabled"), source.get("last_processed"),
        ])

    def upsert_run_stats(self, run_id: str, source_id: str, extracted: int, new: int, dup: int):
        if self._conn is None:
            return
        self._conn.execute("""
            INSERT OR REPLACE INTO run_stats VALUES (?, ?, ?, ?, ?, ?)
        """, [run_id, source_id, extracted, new, dup, time.time()])

    def close(self):
        if self._conn is not None:
            self._conn.close()
