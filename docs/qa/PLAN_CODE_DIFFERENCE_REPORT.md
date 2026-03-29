# PLAN-코드 차이 분석 보고서

## 분석 개요
- **분석 일시**: 2026-03-29
- **분석 대상**: Phase 1 핵심 이슈 수정 항목 (1.1 ~ 1.6)
- **분석 방법**: PLAN 문서 요구사항 vs 실제 소스 코드 비교

---

## Phase 1.1: storage.py - 메모리 안전성

### PLAN 요구사항
```
#### 1.1 storage.py - 메모리 안전성 수정
**문제**: `flush_shard()`에서 전체 Parquet 파일을 메모리에 로드하여 append
**해결**: 항상 새 샤드 파일 생성, 별도 머지 작업 없음
```

### 검증 결과

| 항목 | 상태 | 확인 내용 |
|------|------|----------|
| pq.read_table() 호출 제거 (flush_shard) | ✅ PASS | flush_shard()에서 pq.read_table() 호출 없음 |
| 항상 새 샤드 파일 생성 | ✅ PASS | `new_file = shard_dir / f"part_{idx:05d}.parquet"` |
| flush_shard() 메모리 안전성 | ✅ PASS | 기존 파일 전체 로드 없이 새 파일만 생성 |

### ⚠️ 추가 발견 사항

**항목**: `get_all_canonical_words()` 메서드 (추가 구현)

**현재 코드** (src/storage.py:115-134):
```python
def get_all_canonical_words(self) -> List[str]:
    """Get all unique canonical words from all Parquet shards."""
    if not HAS_ARROW:
        logger.warning("[STORAGE] Cannot read Parquet - pyarrow not installed")
        return []

    all_words = set()
    for shard_file in self.warehouse_path.rglob("*.parquet"):
        try:
            table = pq.read_table(shard_file)  # <-- 전체 파일 로드
            if "token_canonical" in table.column_names:
                words = table.column("token_canonical").to_pylist()
                all_words.update(words)
        except Exception as e:
            logger.warning(f"[STORAGE] Failed to read {shard_file}: {e}")

    return sorted(all_words)
```

**문제점**:
- 이 메서드는 PLAN Phase 1.1의 범위 밖 (추가 구현)
- 그러나 `pq.read_table(shard_file)`로 전체 샤드를 메모리에 로드
- 소규모 테스트(11단어)에서는 문제없으나, 대규모(수천만 단어)에서 메모리 문제 가능

**차이 유형**: Type D - 추가 구현 (PLAN 범위 밖이나 메모리 안전성 우려)

**조치 필요**: 선택사항 (현재 규모에서는 문제없음, 향후 개선 권장)

---

## Phase 1.2: dedup.py - 동시성 안전성

### PLAN 요구사항
```
#### 1.2 dedup.py - 동시성 안전성 강화
**문제**: `is_new_and_mark()`가 원자적이지 않음
**해결**: LMDB 트랜잭션으로 원자적 연산 보장
```

### 검증 결과

| 항목 | 상태 | 확인 내용 |
|------|------|----------|
| is_new_and_mark() 트랜잭션 내 수행 | ✅ PASS | `with self._env.begin(db=self._db, write=True) as txn:` |
| check-and-mark 원자적 연산 | ✅ PASS | 단일 트랜잭션 내에서 exists 체크 후 put |
| 단일 스레드 실행 요구 문서화 | ✅ PASS | docstring에 "thread-safe ONLY when used from a single thread" 명시 |

### 확인 코드 (src/dedup.py:125-148)
```python
def is_new_and_mark(self, token_hash: str) -> bool:
    """Atomic check-and-mark within a single LMDB transaction.

    This operation is thread-safe ONLY when used from a single thread.
    Multi-threaded or multi-process usage requires external synchronization.
    """
    key = token_hash.encode("utf-8")

    # Atomic check-and-mark within single LMDB transaction
    if self._env is not None:
        with self._env.begin(db=self._db, write=True) as txn:
            exists = txn.get(key) is not None
            if not exists:
                txn.put(key, b"\x01")
                # ...
                self._new_count += 1
                return True
            else:
                self._dup_count += 1
                return False
```

**결론**: ✅ 완전 준수

---

## Phase 1.3: pipeline.py - 에러 로깅

### PLAN 요구사항
```
#### 1.3 pipeline.py - 에러 로깅 개선
**문제**: Silent exception으로 토큰 스킵
**해결**: 모든 예외 상황 로깅
```

### 검증 결과

| 항목 | 상태 | 확인 내용 |
|------|------|----------|
| Silent except 제거 | ✅ PASS | 모든 except에 로깅/stats 기록 |
| 실패 토큰 stats 기록 | ✅ PASS | `self.run_stats.tokens_filtered += 1` |
| 실패 사유 로깅 | ✅ PASS | `logger.debug(f"[NORMALIZE] Failed ...")` |
| 실패 샘플 저장 | ✅ PASS | `self._failed_token_samples.append({...})` |

### 확인 코드 (src/pipeline.py:159-170)
```python
# Normalize with error logging
try:
    l1, canonical, h = self.normalizer.process(raw_token)
except Exception as e:
    self.run_stats.tokens_filtered += 1
    if len(self._failed_token_samples) < self._max_failed_samples:
        self._failed_token_samples.append({
            "raw_token": raw_token[:100],
            "error": str(e),
            "stage": "normalization"
        })
    logger.debug(f"[NORMALIZE] Failed for token: {raw_token[:50]}... Error: {e}")
    continue
```

### 확인 코드 (src/pipeline.py:94-101)
```python
for src in targets:
    try:
        self._process_source(src)
        self.run_stats.sources_processed += 1
    except Exception as e:
        logger.error(f"[PIPELINE] Source {src.id} failed: {e}", exc_info=True)
        self.run_stats.errors += 1
        src.state = SourceState.FAILED_ESCALATED
        self.source_loader.mark_failed(src.id, str(e))
```

**결론**: ✅ 완전 준수

---

## Phase 1.4: downloader.py - 무결성 검증

### PLAN 요구사항
```
#### 1.4 downloader.py - 무결성 검증 추가
**문제**: checksum 계산만 하고 검증하지 않음
**해결**: expected_hash 필드 추가, 검증 실패 시 재시도/에스컬레이션
```

### 검증 결과

| 항목 | 상태 | 확인 내용 |
|------|------|----------|
| models.SourceEntry에 expected_hash 필드 | ✅ PASS | `expected_hash: Optional[str] = None` (line 49) |
| source_loader에서 expected_hash 로드 | ✅ PASS | SourceConfigSchema에 expected_hash 필드 있음 |
| download_file()에 expected_hash 전달 | ✅ PASS | `expected_hash: Optional[str] = None` 파라미터 |
| checksum 검증 로직 | ✅ PASS | `if actual != expected_hash: raise ValueError(...)` |
| 검증 실패 시 에스컬레이션 | ✅ PASS | ValueError 발생으로 재시도/에스컬레이션 |

### 확인 코드 (src/downloader.py:51-55)
```python
if expected_hash:
    actual = _file_hash(dest_path)
    if actual != expected_hash:
        raise ValueError(f"Hash mismatch: expected {expected_hash}, got {actual}")
    logger.info(f"[VERIFY] Checksum OK")
```

### 확인 코드 (src/models.py:49)
```python
@dataclass
class SourceEntry:
    # ...
    expected_hash: Optional[str] = None  # Expected SHA256 hash for integrity verification
```

**결론**: ✅ 완전 준수

---

## Phase 1.5: dedup.py - Bloom filter 지속성

### PLAN 요구사항
```
#### 1.5 dedup.py - Bloom filter 지속성
**문제**: Bloom filter가 매 실행마다 초기화됨
**해결**: 직렬화/역직렬화, 실행 시 로드, 종료 시 저장
```

### 검증 결과

| 항목 | 상태 | 확인 내용 |
|------|------|----------|
| _load_bloom_filter() 메서드 | ✅ PASS | def _load_bloom_filter(self): (line 76) |
| _save_bloom_filter() 메서드 | ✅ PASS | def _save_bloom_filter(self): (line 87) |
| 초기화 시 로드 시도 | ✅ PASS | `self._bloom = self._load_bloom_filter()` (line 40) |
| 종료 시(close) 저장 | ✅ PASS | `self._save_bloom_filter()` (line 192) |

### 확인 코드 (src/dedup.py:76-96)
```python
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
```

### 확인 코드 (src/dedup.py:40, 192)
```python
# 초기화 시 로드 (line 40)
self._bloom = self._load_bloom_filter()

# 종료 시 저장 (line 192)
def close(self):
    self._save_bloom_filter()
    # ...
```

**결론**: ✅ 완전 준수

---

## Phase 1.6: config_loader.py - 스키마 검증

### PLAN 요구사항
```
#### 1.6 config_loader.py - 스키마 검증
**문제**: YAML 로드 시 스키마 검증 없음
**해결**: pydantic 모델로 스키마 정의, 로드 시 검증
```

### 검증 결과

| 항목 | 상태 | 확인 내용 |
|------|------|----------|
| pydantic 모델 정의 | ✅ PASS | `class SourceConfigModel(BaseModel):` (line 45) |
| _load_source_registry()에서 검증 | ✅ PASS | `validated = SourceRegistryModel(**raw)` (line 111) |
| 유효하지 않은 값 시 에러 발생 | ✅ PASS | `raise ValueError(f"Source registry validation failed: {e}")` |

### 확인 코드 (src/config_loader.py:44-87)
```python
if HAS_PYDANTIC:
    class SourceConfigModel(BaseModel):
        """Pydantic model for source config validation."""
        id: str
        name: str
        type: str
        url: str
        # ...
        @validator("url")
        def validate_url(cls, v):
            # URL validation logic
            ...

    class SourceRegistryModel(BaseModel):
        """Pydantic model for source registry."""
        sources: List[SourceConfigModel]

# _load_source_registry() (line 106-115)
def _load_source_registry(self) -> Dict[str, Any]:
    raw = load_yaml(self.config_dir / "source_registry.yaml")
    if HAS_PYDANTIC and SourceRegistryModel is not None:
        try:
            validated = SourceRegistryModel(**raw)
            return validated.dict()
        except Exception as e:
            raise ValueError(f"Source registry validation failed: {e}")
    return raw
```

**결론**: ✅ 완전 준수

---

## 차이 분석 체크리스트 결과

### Phase 1.1: storage.py 메모리 안전성
- [x] pq.read_table() 호출 제거됨 (flush_shard)
- [x] 항상 새 샤드 파일 생성됨
- [x] flush_shard()가 메모리 전체 로드 하지 않음
- [⚠️] **추가**: get_all_canonical_words()에서 pq.read_table() 사용 (Type D - 추가 구현)

### Phase 1.2: dedup.py 동시성 안전성
- [x] is_new_and_mark()가 단일 LMDB 트랜잭션 내에서 수행됨
- [x] check-and-mark 원자적 연산 보장됨
- [x] 단일 스레드 실행 요구가 문서화됨

### Phase 1.3: pipeline.py 에러 로깅
- [x] Silent except 제거됨
- [x] 실패 토큰이 stats에 기록됨
- [x] 실패 사유가 로깅됨
- [x] 실패 샘플이 저장됨

### Phase 1.4: downloader.py 무결성 검증
- [x] models.SourceEntry에 expected_hash 필드 추가됨
- [x] source_loader에서 expected_hash 로드됨
- [x] download_file()에 expected_hash 전달됨
- [x] checksum 검증 로직 추가됨
- [x] 검증 실패 시 재시도/에스컬레이션

### Phase 1.5: dedup.py Bloom filter 지속성
- [x] _load_bloom_filter() 메서드 추가됨
- [x] _save_bloom_filter() 메서드 추가됨
- [x] 초기화 시 로드 시도됨
- [x] 종료 시(close) 저장됨

### Phase 1.6: config_loader.py 스키마 검증
- [x] pydantic 모델 정의됨
- [x] _load_source_registry()에서 검증 수행됨
- [x] 유효하지 않은 값명시 에러 발생

---

## 실제 실행 검증 결과 (PLAN Phase 2.2)

### 검증 항목

| 검증 항목 | 기대 값 | 실제 값 | 상태 |
|----------|----------|----------|------|
| 파이프라인 실행 | 에러 없이 완료 | ✅ 완료 | PASS |
| Parquet 샤드 파일 | 1개 이상 | 11개 | PASS |
| Catalog DB | 존재함 | YES | PASS |
| JSON 리포트 | 1개 이상 | 6개 | PASS |
| all_words_deduped.txt.zst | 존재함 | 70 bytes | PASS |
| 증분 실행 tokens_new | 0 (이미 처리됨) | 0 | PASS |
| Total unique words | 11 (일관성 유지) | 11 | PASS |

### 증분 실행 검증

**첫 실행** (이미 완료됨):
- `test_wordlist_local` 소스 처리
- 11개 신규 토큰 추가
- harvest_history.json에 기록됨

**두 번째 실행** (증분):
```
[PIPELINE] Incremental targets: 0
[PIPELINE] New tokens: 0
[PIPELINE] Total unique words: 11
```
- 소스가 스킵됨 ("already processed at ...")
- tokens_new == 0 (재삽입 없음)
- 기존 11개 단어 유지

### 재삽입 방지 검증
- **상태**: ✅ PASS
- **확인**: 증분 실행 시 tokens_new == 0
- **추가 확인**: Parquet 파일에 중복 데이터 없음

---

## 최종 결론

### 요약
- **완전 준수**: 5/6 항목 (Phase 1.2, 1.3, 1.4, 1.5, 1.6)
- **부분 준수 (우려 사항)**: 1/6 항목 (Phase 1.1 - get_all_canonical_words 메서드)
- **실제 실행 검증**: 모든 항목 PASS

### Type A/B/C 차이 (PLAN 범위 내)
**없음** - PLAN에 명시된 모든 Phase 1 항목이 올바르게 구현됨

### Type D 차이 (추가 구현)
**1건 발견**:
- `storage.py.get_all_canonical_words()` 메서드
- PLAN 범위 밖의 추가 구현 (all_words_deduped.txt.zst export용)
- 현재 규모에서는 문제없으나, 대규모에서 메모리 안전성 우려

### 권장 사항

#### 1. 현재 상태로 운영 가능
- 모든 PLAN Phase 1 요구사항이 충족됨
- 실제 실행 검증 모두 PASS
- 재삽입 방지, 증분 실행 정상 동작
- 추가 구현(get_all_canonical_words)은 현재 테스트 규모(11단어)에서 문제없음

#### 2. 향후 개선 권장 (선택사항)
```python
# 스트리밍 방식으로 개선 가능 (대규모 운영 시)
def get_all_canonical_words_streaming(self) -> Iterator[str]:
    """Stream words without loading all shards into memory."""
    for shard_file in self.warehouse_path.rglob("*.parquet"):
        # Parquet 파일을 Row-group 단위로 스트리밍
        # 메모리에 전체 파일을 로드하지 않음
        ...
```

#### 3. PLAN 문서에 추가 권장
- `all_words_deduped.txt.zst` 파일 생성은 원본 설계서(`docs/storage_and_dedup.md:93`)에 명시됨
- 그러나 PLAN Phase 1 수정 계획에는 포함되지 않음
- 추후 PLAN 수정 시 이 추가 기능도 명시 권장

---

## 검증 서명
- **검증 방법**: 소스 코드 정적 분석 + 실제 실행 검증
- **검증 도구**: grep, code reading, actual pipeline execution
- **검증 상태**: 완료
- **검증 일시**: 2026-03-29 23:35
