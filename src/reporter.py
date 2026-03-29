"""Reporter - generate run reports and update markers."""
from __future__ import annotations
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List
import zstandard as zstd

logger = logging.getLogger(__name__)


class Reporter:
    def __init__(self, reports_path: Path, exports_path: Path, samples_path: Path):
        self.reports_path = reports_path
        self.exports_path = exports_path
        self.samples_path = samples_path
        for p in [reports_path, exports_path, samples_path]:
            p.mkdir(parents=True, exist_ok=True)

    def write_run_report(self, run_id: str, stats: dict, source_stats: List[dict], new_tokens_sample: List[str], failed_samples: List[dict] = None):
        ts = datetime.now(timezone.utc).isoformat()
        report = {
            "run_id": run_id,
            "generated_at": ts,
            "run_stats": stats,
            "source_stats": source_stats,
            "new_tokens_sample": new_tokens_sample[:100],
            "failed_token_samples": failed_samples or [],
        }
        json_path = self.reports_path / f"run_{run_id}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"[REPORT] Written: {json_path}")

        md_path = self.reports_path / f"run_{run_id}.md"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(f"# Run Report: {run_id}\n\n")
            f.write(f"Generated: {ts}\n\n")
            f.write("## Summary\n\n")
            f.write(f"- Sources processed: {stats.get('sources_processed', 0)}\n")
            f.write(f"- Tokens extracted: {stats.get('tokens_extracted', 0):,}\n")
            f.write(f"- **New tokens added: {stats.get('tokens_new', 0):,}**\n")
            f.write(f"- Duplicates skipped: {stats.get('tokens_duplicate', 0):,}\n")
            f.write(f"- Filtered/failed: {stats.get('tokens_filtered', 0):,}\n")
            f.write(f"- Errors: {stats.get('errors', 0)}\n\n")
            if source_stats:
                f.write("## Per-Source Stats\n\n")
                f.write("| Source | Extracted | New | Duplicate |\n")
                f.write("|--------|-----------|-----|----------|\n")
                for s in source_stats:
                    f.write(f"| {s['source_id']} | {s.get('extracted',0):,} | {s.get('new',0):,} | {s.get('duplicate',0):,} |\n")
            if new_tokens_sample:
                f.write("\n## Sample New Tokens (first 50)\n\n")
                f.write("```\n")
                for t in new_tokens_sample[:50]:
                    f.write(t + "\n")
                f.write("```\n")
            if failed_samples:
                f.write("\n## Failed/Filtered Token Samples\n\n")
                f.write("| Raw Token | Stage | Error |\n")
                f.write("|-----------|-------|-------|\n")
                for fs in failed_samples[:50]:
                    f.write(f"| {fs.get('raw_token', '')[:30]} | {fs.get('stage', '')} | {fs.get('error', '')[:30]} |\n")
        logger.info(f"[REPORT] Written: {md_path}")

    def write_new_tokens_export(self, run_id: str, tokens: List[str]):
        out = self.exports_path / f"new_tokens_{run_id}.txt"
        with open(out, "w", encoding="utf-8") as f:
            for t in tokens:
                f.write(t + "\n")
        logger.info(f"[EXPORT] New tokens: {out} ({len(tokens):,} tokens)")

    def write_sample(self, run_id: str, tokens: List[str], label: str = "sample"):
        out = self.samples_path / f"{label}_{run_id}.txt"
        with open(out, "w", encoding="utf-8") as f:
            for t in tokens[:1000]:
                f.write(t + "\n")
        logger.info(f"[SAMPLE] Written: {out}")

    def write_failed_samples(self, run_id: str, failed_samples: List[dict]):
        """Write failed/filtered token samples for debugging."""
        out = self.reports_path / f"failed_tokens_{run_id}.json"
        with open(out, "w", encoding="utf-8") as f:
            json.dump(failed_samples, f, indent=2, ensure_ascii=False)
        logger.info(f"[FAILED] Written {len(failed_samples)} failed samples to {out}")

    def write_all_words_deduped(self, all_words: List[str], exports_path: Path = None):
        """Write all deduplicated words to a zstandard-compressed text file.

        This creates the `all_words_deduped.txt.zst` file specified in the original design:
        docs/storage_and_dedup.md line 93: "deduped flat export: all_words_deduped.txt.zst"

        Args:
            all_words: List of all unique canonical tokens (sorted)
            exports_path: Path to exports directory (defaults to self.exports_path)
        """
        if exports_path is None:
            exports_path = self.exports_path

        output_file = exports_path / "all_words_deduped.txt.zst"

        # Create zstandard compressor
        cctx = zstd.ZstdCompressor(level=3)

        # Build the entire content as a single string and compress as one block
        content = "\n".join(all_words) + "\n"
        compressed = cctx.compress(content.encode("utf-8"))

        with open(output_file, "wb") as f:
            f.write(compressed)

        logger.info(f"[EXPORT] All deduplicated words: {output_file} ({len(all_words):,} tokens, zstd compressed)")
        return output_file

    def read_all_words_deduped(self, exports_path: Path = None) -> List[str]:
        """Read all deduplicated words from the zstandard-compressed file.

        Args:
            exports_path: Path to exports directory (defaults to self.exports_path)

        Returns:
            List of unique canonical tokens (sorted)
        """
        if exports_path is None:
            exports_path = self.exports_path

        input_file = exports_path / "all_words_deduped.txt.zst"

        if not input_file.exists():
            return []

        dctx = zstd.ZstdDecompressor()
        all_words = []

        with open(input_file, "rb") as f:
            # Decompress the entire file
            decompressed = dctx.decompress(f.read())
            for line in decompressed.decode("utf-8").splitlines():
                all_words.append(line)

        return all_words
