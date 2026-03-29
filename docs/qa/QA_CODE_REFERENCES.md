# QA Code Reference Guide

## Quick File:Line References for Phase 1 Verification

### storage.py - Memory Safety
```
Line 70-109:  flush_shard() method
  - Line 94:  existing = sorted(shard_dir.glob("part_*.parquet"))  # Only lists files
  - Line 98:  new_file = shard_dir / f"part_{idx:05d}.parquet"    # Creates new file
  - Line 106: table = pa.table(rows, schema=SCHEMA)               # Builds from buffer
  - Line 107: pq.write_table(table, new_file, ...)               # Only writes, never reads
```

### dedup.py - Atomic Operations
```
Line 40:      self._bloom = self._load_bloom_filter()            # Load persistence
Line 76-85:    _load_bloom_filter() method                        # Load implementation
Line 87-96:    _save_bloom_filter() method                        # Save implementation
Line 125-159:  is_new_and_mark() method                           # Atomic check-and-mark
  - Line 136:  with self._env.begin(db=self._db, write=True)     # Single transaction
  - Line 137:  exists = txn.get(key)                             # Atomic check
  - Line 139:  txn.put(key, b"\x01")                             # Atomic mark
  - Line 192:  self._save_bloom_filter()                         # Save on close
```

### pipeline.py - Error Handling
```
Line 65:      self._failed_token_samples: List[dict] = []        # Error tracking
Line 66:      self._max_failed_samples = 100                      # Size limit
Line 98:      logger.error(..., exc_info=True)                    # Source failure logging
Line 139:     logger.warning(...)                                 # Parser missing warning
Line 163-169:  except Exception as e:                             # Normalization error handling
  - Line 164:  self._failed_token_samples.append({...})          # Track failed tokens
  - Line 169:  logger.debug(...)                                 # Error logging
Line 246:      self._failed_token_samples                         # Include in report
Line 249-250:  if self._failed_token_samples:                    # Write failed samples
```

### downloader.py - Hash Verification
```
Line 22:      expected_hash: Optional[str] = None                # Parameter
Line 51-55:    if expected_hash:                                  # Local file verification
  - Line 52:  actual = _file_hash(dest_path)
  - Line 53:  if actual != expected_hash: raise ValueError(...)
Line 87-91:    if expected_hash:                                  # Remote file verification
  - Line 88:  actual = _file_hash(dest_path)
  - Line 89:  if actual != expected_hash: raise ValueError(...)
Line 105-110:  _file_hash() function                              # Hash calculation
```

### config_loader.py - Schema Validation
```
Line 11:      from pydantic import BaseModel, Field, validator   # Import
Line 45-58:    class SourceConfigModel(BaseModel)                # Model definition
Line 60-67:    @validator("url")                                 # URL validator
  - Line 65:  if not v.startswith(("http://", "https://", ...))  # Local path support
Line 69-75:    @validator("id")                                  # ID validator
Line 77-88:    @validator("type")                                # Type validator
Line 90-92:    class SourceRegistryModel(BaseModel)              # Registry model
Line 110-116:  _load_source_registry()                           # Validation applied
  - Line 112:  validated = SourceRegistryModel(**raw)           # Validate
  - Line 113:  return validated.dict()                          # Return validated
```

## Verification Commands

### Check for unsafe Parquet reads
```bash
grep -n "pq.read_table" src/storage.py
# Expected: No output (no unsafe reads)
```

### Verify atomic transaction scope
```bash
sed -n '136,148p' src/dedup.py
# Expected: with self._env.begin(...) wrapping both get and put
```

### Verify Bloom persistence methods
```bash
grep -n "_load_bloom_filter\|_save_bloom_filter" src/dedup.py
# Expected: Lines 40, 76, 87, 192
```

### Verify hash verification
```bash
grep -n "expected_hash" src/downloader.py
# Expected: Lines 22, 51, 54, 87, 90
```

### Verify pydantic models
```bash
grep -n "BaseModel\|@validator" src/config_loader.py
# Expected: Lines 11, 45, 60, 69, 77, 90
```

### Verify error logging
```bash
grep -n "_failed_token_samples\|logger.error\|logger.debug.*Error" src/pipeline.py
# Expected: Lines 65, 98, 163, 164, 169, 174, 175, 246, 249, 250, 255, 256
```

## Test Data Reference

### Test Wordlist
```
File: data/test_wordlist.txt
Tokens: apple, banana, cherry, date, elderberry, fig, grape, honeydew, kiwi, lemon, mango
Count: 11 tokens
```

### Expected Shard Distribution
```
ap/part_00000.parquet  -> apple
ba/part_00000.parquet  -> banana
ch/part_00000.parquet  -> cherry
da/part_00000.parquet  -> date
el/part_00000.parquet  -> elderberry
fi/part_00000.parquet  -> fig
gr/part_00000.parquet  -> grape
ho/part_00000.parquet  -> honeydew
ki/part_00000.parquet  -> kiwi
le/part_00000.parquet  -> lemon
ma/part_00000.parquet  -> mango
```

### Expected Run Results
```
First run:
  - tokens_extracted: 11
  - tokens_new: 11
  - tokens_duplicate: 0
  - sources_processed: 1

Second run (incremental):
  - tokens_extracted: 0
  - tokens_new: 0
  - tokens_duplicate: 0
  - sources_processed: 0 (source skipped)
```

## Output File Locations

```
data/warehouse/*/part_*.parquet          -> Parquet shards
data/catalog/catalog.duckdb              -> Metadata catalog
data/registry/bloom_filter.pkl           -> Bloom filter persistence
data/registry/exact_registry/            -> LMDB exact registry
data/harvest_history.json                -> Source processing history
output/reports/run_*.json                -> JSON run reports
output/reports/run_*.md                  -> Markdown run reports
output/exports/new_tokens_*.txt          -> New token exports
output/samples/sample_*.txt              -> Token samples
```
