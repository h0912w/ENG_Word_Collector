# QA 문서 폴더

이 폴더는 ENG Word Collector 프로젝트의 QA 검증 보고서와 관련 자료를 포함합니다.

## 문서 목록

### QA 검증 보고서

| 문서 | 내용 | 생성 일시 |
|------|------|----------|
| `QA_SUMMARY.md` | QA 검증 결과 요약 | 2026-03-29 |
| `QA_VERIFICATION_REPORT.md` | 상세 검증 보고서 (200+ 라인) | 2026-03-29 |
| `QA_CODE_REFERENCES.md` | 파일:줄번호 참조 가이드 | 2026-03-29 |
| `PLAN_CODE_DIFFERENCE_REPORT.md` | PLAN-코드 차이 분석 보고서 | 2026-03-29 |

### 참고 자료

| 문서 | 내용 |
|------|------|
| `export_all_words.py` | 전체 단어 추출 스크립트 (참고용, 기능은 src/reporter.py에 통합됨) |

## QA 검증 결과

### 최종 상태: ✅ APPROVED

| 검증 항목 | 상태 |
|----------|------|
| Phase 1.1 storage.py 메모리 안전성 | ✅ PASS |
| Phase 1.2 dedup.py 동시성 안전성 | ✅ PASS |
| Phase 1.3 pipeline.py 에러 로깅 | ✅ PASS |
| Phase 1.4 downloader.py 무결성 검증 | ✅ PASS |
| Phase 1.5 dedup.py Bloom 지속성 | ✅ PASS |
| Phase 1.6 config_loader.py 스키마 검증 | ✅ PASS |
| 실제 실행 검증 | ✅ PASS |
| 재삽입 방지 검증 | ✅ PASS |
| 증분 실행 검증 | ✅ PASS |

### 검증 방법

- **실제 파이프라인 실행**: `python run.py collect`
- **증분 실행 검증**: 재실행 시 tokens_new == 0 확인
- **출력 파일 검증**: Parquet, Catalog, Reports, Exports 생성 확인

## 관련 문서

- 원본 설계서: `../storage_and_dedup.md`
- PLAN 문서: `C:\Users\h0912\.claude\plans\squishy-swimming-clock.md`
- CLAUDE.md: `../../CLAUDE.md`

---

**참고**: 이 폴더의 문서는 qa-fullstack-guardian 에이전트에 의해 생성되었습니다.
