"""Downloader - HTTP download with retry, checksum, resume."""
from __future__ import annotations
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Optional

import requests

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024  # 1MB


def download_file(
    url: str,
    dest_path: Path,
    max_retries: int = 3,
    retry_delay: int = 5,
    expected_hash: Optional[str] = None,
    timeout: int = 60,
) -> Path:
    """Download file with retry and optional hash verification.

    Supports both remote HTTP(S) URLs and local file paths.
    For local file paths (starting with 'data/', './', '../', or '/'),
    the file is copied or symlinked instead of downloaded.
    """
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    # Handle local file paths
    if url.startswith(("data/", "./", "../", "/")):
        source_path = Path(url).resolve()
        if not source_path.exists():
            raise FileNotFoundError(f"Local source file not found: {source_path}")

        logger.info(f"[LOCAL] Copying local file: {source_path} -> {dest_path}")

        # If source and destination are the same (same file), just verify
        if dest_path.exists() and dest_path.resolve() == source_path:
            logger.info(f"[SKIP] Source and destination are the same file")
        else:
            # Copy the file
            import shutil
            shutil.copy2(source_path, dest_path)
            logger.info(f"[DONE] Copied: {dest_path} ({dest_path.stat().st_size:,} bytes)")

        # Verify hash if provided
        if expected_hash:
            actual = _file_hash(dest_path)
            if actual != expected_hash:
                raise ValueError(f"Hash mismatch: expected {expected_hash}, got {actual}")
            logger.info(f"[VERIFY] Checksum OK")

        return dest_path

    # Handle remote HTTP(S) URLs
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"[DOWNLOAD] {url} -> {dest_path} (attempt {attempt})")
            headers = {}
            # Resume support
            downloaded = 0
            if dest_path.exists():
                downloaded = dest_path.stat().st_size
                if downloaded > 0:
                    headers["Range"] = f"bytes={downloaded}-"
                    logger.info(f"[RESUME] from byte {downloaded}")

            with requests.get(url, headers=headers, stream=True, timeout=timeout) as resp:
                if resp.status_code == 416:
                    # Range not satisfiable - already complete
                    logger.info(f"[DONE] Already downloaded: {dest_path}")
                    break
                resp.raise_for_status()

                mode = "ab" if downloaded > 0 and resp.status_code == 206 else "wb"
                with open(dest_path, mode) as f:
                    for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                        if chunk:
                            f.write(chunk)

            logger.info(f"[DONE] Downloaded: {dest_path} ({dest_path.stat().st_size:,} bytes)")

            if expected_hash:
                actual = _file_hash(dest_path)
                if actual != expected_hash:
                    raise ValueError(f"Hash mismatch: expected {expected_hash}, got {actual}")
                logger.info(f"[VERIFY] Checksum OK")

            return dest_path

        except Exception as e:
            logger.warning(f"[FAIL] Download attempt {attempt}/{max_retries}: {e}")
            if attempt < max_retries:
                time.sleep(retry_delay)
            else:
                raise RuntimeError(f"Download failed after {max_retries} attempts: {url}") from e

    return dest_path


def _file_hash(path: Path, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def file_hash(path: Path) -> str:
    return _file_hash(path)
